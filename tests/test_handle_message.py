import asyncio

import pytest

from app.application.handle_message import (
    APOLOGY_MESSAGE,
    AUDIO_ERROR_MESSAGE,
    AUDIO_TOO_LONG_MESSAGE,
    NON_TEXT_MESSAGE,
    IncomingMessage,
    handle_message,
)
from app.application.user_locks import UserLocks
from app.domain.voice import AudioTooLong, InvalidAudio


class FakeSender:
    def __init__(self, fail: bool = False):
        self.sent: list[tuple[str, str]] = []
        self.fail = fail

    async def send_text(self, to: str, body: str) -> None:
        if self.fail:
            raise RuntimeError("WhatsApp caído")
        self.sent.append((to, body))


class FakeResponder:
    """Sustituye a OpenAI: devuelve una respuesta fija o falla a propósito."""

    def __init__(self, answer: str = "Respuesta de la IA", fail: bool = False):
        self.answer = answer
        self.fail = fail
        self.received: list[tuple[str, str]] = []
        self.remembered: list[tuple[str, str, str]] = []

    async def reply(self, user_id: str, text: str) -> str:
        self.received.append((user_id, text))
        if self.fail:
            raise RuntimeError("OpenAI caído")
        return self.answer

    async def remember(self, user_id: str, text: str, answer: str) -> None:
        self.remembered.append((user_id, text, answer))


def text_message(text: str = "Hola") -> IncomingMessage:
    return IncomingMessage(message_id="wamid.1", sender="34600111222", account="34600111222", type="text", text=text)


@pytest.mark.anyio
async def test_text_message_is_answered_by_the_ai():
    sender, responder = FakeSender(), FakeResponder(answer="¡Hola! ¿En qué te ayudo?")

    await handle_message(text_message("Hola"), sender, responder, UserLocks())

    # El agente recibe QUIÉN escribe (para sus herramientas) y QUÉ escribe.
    assert responder.received == [("34600111222", "Hola")]
    assert sender.sent == [("34600111222", "¡Hola! ¿En qué te ayudo?")]


@pytest.mark.anyio
async def test_ai_failure_sends_apology():
    sender, responder = FakeSender(), FakeResponder(fail=True)

    await handle_message(text_message(), sender, responder, UserLocks())

    assert sender.sent == [("34600111222", APOLOGY_MESSAGE)]


@pytest.mark.anyio
async def test_non_text_message_does_not_call_the_ai():
    sender, responder = FakeSender(), FakeResponder()
    image = IncomingMessage(message_id="wamid.2", sender="34600111222", account="34600111222", type="image")

    await handle_message(image, sender, responder, UserLocks(), FakeListener())

    assert responder.received == []
    assert sender.sent == [("34600111222", NON_TEXT_MESSAGE)]


@pytest.mark.anyio
async def test_send_failure_is_logged_not_raised(caplog):
    # Se ejecuta en segundo plano: una excepción aquí no tendría a quién llegar.
    await handle_message(text_message(), FakeSender(fail=True), FakeResponder(), UserLocks())

    assert "No se pudo responder" in caplog.text


# --- Mensajes seguidos (Hito 5): un candado por usuaria ---


class SlowResponder:
    """Tarda un poco y apunta cuándo empieza y termina cada mensaje."""

    def __init__(self, fail_on: str | None = None):
        self.events: list[str] = []
        self.fail_on = fail_on

    async def reply(self, user_id: str, text: str) -> str:
        self.events.append(f"empieza {text}")
        await asyncio.sleep(0.01)  # aquí, sin candado, el otro mensaje se colaría
        self.events.append(f"termina {text}")
        if text == self.fail_on:
            raise RuntimeError("OpenAI caído")
        return f"R: {text}"

    async def remember(self, user_id: str, text: str, answer: str) -> None:
        pass


def msg(text: str, sender: str = "34600111222", account: str | None = None) -> IncomingMessage:
    return IncomingMessage(
        message_id=f"wamid.{text}", sender=sender, account=account or sender, type="text", text=text
    )


@pytest.mark.anyio
async def test_same_user_messages_are_processed_one_after_another():
    sender, responder, locks = FakeSender(), SlowResponder(), UserLocks()

    await asyncio.gather(
        handle_message(msg("uno"), sender, responder, locks),
        handle_message(msg("dos"), sender, responder, locks),
    )

    assert responder.events == ["empieza uno", "termina uno", "empieza dos", "termina dos"]
    assert [body for _, body in sender.sent] == ["R: uno", "R: dos"]


@pytest.mark.anyio
async def test_different_users_do_not_wait_for_each_other():
    sender, responder, locks = FakeSender(), SlowResponder(), UserLocks()

    await asyncio.gather(
        handle_message(msg("ana", "34600000001"), sender, responder, locks),
        handle_message(msg("bea", "34600000002"), sender, responder, locks),
    )

    assert responder.events[:2] == ["empieza ana", "empieza bea"]


@pytest.mark.anyio
async def test_failure_releases_the_lock_for_the_next_message():
    sender, responder, locks = FakeSender(), SlowResponder(fail_on="uno"), UserLocks()

    await asyncio.gather(
        handle_message(msg("uno"), sender, responder, locks),
        handle_message(msg("dos"), sender, responder, locks),
    )

    assert [body for _, body in sender.sent] == [APOLOGY_MESSAGE, "R: dos"]


# --- Qué se guarda en el historial (Hito 5): solo lo que llegó de verdad ---


@pytest.mark.anyio
async def test_exchange_is_remembered_after_a_successful_send():
    sender, responder = FakeSender(), FakeResponder(answer="¡Hola!")

    await handle_message(text_message("Hola"), sender, responder, UserLocks())

    assert responder.remembered == [("34600111222", "Hola", "¡Hola!")]


@pytest.mark.anyio
async def test_nothing_is_remembered_when_the_send_fails():
    # Visto en la prueba real: con el token caducado (401) nada llegaba al móvil,
    # pero el historial guardaba las respuestas como si hubieran llegado.
    responder = FakeResponder(answer="¡Hola!")

    await handle_message(text_message("Hola"), FakeSender(fail=True), responder, UserLocks())

    assert responder.remembered == []


@pytest.mark.anyio
async def test_apology_is_not_remembered():
    responder = FakeResponder(fail=True)

    await handle_message(text_message("Hola"), FakeSender(), responder, UserLocks())

    assert responder.remembered == []


@pytest.mark.anyio
async def test_non_text_message_is_not_remembered():
    responder = FakeResponder()
    audio = IncomingMessage(message_id="wamid.3", sender="34600111222", account="34600111222", type="audio")

    await handle_message(audio, FakeSender(), responder, UserLocks())

    assert responder.remembered == []


@pytest.mark.anyio
async def test_history_save_failure_is_logged_and_ignored(caplog):
    # El historial se guarda DESPUÉS de enviar: si Postgres falla ahí, la usuaria
    # ya tiene su respuesta. Se registra (sin contenido) y no se propaga.
    class FailingRemember(FakeResponder):
        async def remember(self, user_id, text, answer):
            raise ConnectionError("Postgres caído")

    sender = FakeSender()
    await handle_message(
        text_message("Hola secreto"), sender, FailingRemember(answer="¡Hola!"), UserLocks()
    )

    assert sender.sent == [("34600111222", "¡Hola!")]  # la usuaria tiene su respuesta
    assert "No se pudo guardar el historial" in caplog.text
    assert "Hola secreto" not in caplog.text


# --- Notas de voz (Hito 12) ---


class FakeListener:
    """Sustituye a la transcripción: devuelve un texto fijo o falla a propósito."""

    def __init__(self, heard: str = "Lo que dijo", error: Exception | None = None):
        self.heard = heard
        self.error = error
        self.asked: list[tuple[str, str]] = []

    async def transcribe(self, media_id: str, account: str) -> str:
        self.asked.append((media_id, account))
        if self.error:
            raise self.error
        return self.heard


def voice_message() -> IncomingMessage:
    return IncomingMessage(message_id="wamid.3", sender="34600111222", account="34600111222", type="audio", media_id="MEDIA_ID")


@pytest.mark.anyio
async def test_voice_note_is_answered_showing_what_was_heard():
    sender, responder = FakeSender(), FakeResponder(answer="Hecho: guardado.")
    listener = FakeListener(heard="Asígnale Calle Juanito los jueves")

    await handle_message(voice_message(), sender, responder, UserLocks(), listener)

    assert listener.asked == [("MEDIA_ID", "34600111222")]
    assert responder.received == [("34600111222", "Asígnale Calle Juanito los jueves")]
    # Lo entendido va delante: así un error de transcripción se ve al momento.
    assert sender.sent == [("34600111222", "🎤 «Asígnale Calle Juanito los jueves»\n\nHecho: guardado.")]
    # Al historial va la transcripción y la respuesta (sin la línea 🎤).
    assert responder.remembered == [("34600111222", "Asígnale Calle Juanito los jueves", "Hecho: guardado.")]


@pytest.mark.anyio
async def test_voice_note_not_understood_asks_to_repeat():
    sender, responder = FakeSender(), FakeResponder()

    await handle_message(
        voice_message(), sender, responder, UserLocks(), FakeListener(error=InvalidAudio("x"))
    )

    assert responder.received == []
    assert sender.sent == [("34600111222", AUDIO_ERROR_MESSAGE)]
    assert responder.remembered == []


@pytest.mark.anyio
async def test_unexpected_transcription_failure_asks_to_repeat(caplog):
    sender, responder = FakeSender(), FakeResponder()

    await handle_message(
        voice_message(), sender, responder, UserLocks(), FakeListener(error=RuntimeError("OpenAI caído"))
    )

    assert sender.sent == [("34600111222", AUDIO_ERROR_MESSAGE)]
    assert "wamid.3" in caplog.text  # se registra para poder investigarlo


@pytest.mark.anyio
async def test_too_long_voice_note_says_so():
    sender, responder = FakeSender(), FakeResponder()

    await handle_message(
        voice_message(), sender, responder, UserLocks(), FakeListener(error=AudioTooLong("x"))
    )

    assert sender.sent == [("34600111222", AUDIO_TOO_LONG_MESSAGE)]


@pytest.mark.anyio
async def test_long_voice_note_echo_is_shortened_so_the_reply_fits_in_whatsapp():
    # Revisión del Hito 12: WhatsApp rechaza textos de más de 4096 caracteres.
    # Un audio de ~5 min transcrito los supera: los datos se guardaban, pero la
    # usuaria no recibía ni lo entendido ni la confirmación.
    sender, responder = FakeSender(), FakeResponder(answer="Hecho: guardado.")

    await handle_message(voice_message(), sender, responder, UserLocks(), FakeListener(heard="a" * 5000))

    body = sender.sent[0][1]
    assert len(body) <= 4096
    assert body.startswith("🎤 «aaa")
    assert "…»" in body  # se nota que está recortado
    assert body.endswith("Hecho: guardado.")  # la confirmación llega entera
    assert responder.received[0][1] == "a" * 5000  # el agente recibe el audio completo


@pytest.mark.anyio
async def test_very_long_answer_is_cut_to_whatsapp_limit():
    sender, responder = FakeSender(), FakeResponder(answer="b" * 5000)

    await handle_message(text_message(), sender, responder, UserLocks())

    assert len(sender.sent[0][1]) <= 4096


@pytest.mark.anyio
async def test_ai_failure_after_voice_note_shows_what_was_heard_and_apologises():
    sender, responder = FakeSender(), FakeResponder(fail=True)

    await handle_message(voice_message(), sender, responder, UserLocks(), FakeListener(heard="Hola"))

    assert sender.sent == [("34600111222", f"🎤 «Hola»\n\n{APOLOGY_MESSAGE}")]
    assert responder.remembered == []


# --- Cuentas (Hito 11): datos por cuenta, respuesta al móvil que escribió ---


@pytest.mark.anyio
async def test_data_goes_to_the_account_and_reply_to_the_phone():
    sender, responder = FakeSender(), FakeResponder()

    await handle_message(msg("hola", sender="34622222222", account="madre"), sender, responder, UserLocks())

    assert responder.received == [("madre", "hola")]
    assert responder.remembered[0][0] == "madre"
    assert sender.sent[0][0] == "34622222222"


@pytest.mark.anyio
async def test_two_phones_of_one_account_share_the_lock():
    # Sus dos móviles casi a la vez: el segundo espera al primero (comparten historial).
    sender, responder, locks = FakeSender(), SlowResponder(), UserLocks()

    await asyncio.gather(
        handle_message(msg("uno", sender="34611111111", account="madre"), sender, responder, locks),
        handle_message(msg("dos", sender="34622222222", account="madre"), sender, responder, locks),
    )

    assert responder.events == ["empieza uno", "termina uno", "empieza dos", "termina dos"]
    assert [to for to, _ in sender.sent] == ["34611111111", "34622222222"]


@pytest.mark.anyio
async def test_voice_note_is_transcribed_for_the_account():
    # Los nombres que se esperan oír son los de la CUENTA (sus móviles comparten datos).
    listener = FakeListener(heard="Hola")
    message = IncomingMessage(
        message_id="wamid.9", sender="34600111222", account="madre", type="audio", media_id="MEDIA_ID"
    )

    await handle_message(message, FakeSender(), FakeResponder(), UserLocks(), listener)

    assert listener.asked == [("MEDIA_ID", "madre")]

import pytest

from app.application.handle_message import (
    APOLOGY_MESSAGE,
    NON_TEXT_MESSAGE,
    IncomingMessage,
    handle_message,
)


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

    async def reply(self, user_id: str, text: str) -> str:
        self.received.append((user_id, text))
        if self.fail:
            raise RuntimeError("OpenAI caído")
        return self.answer


def text_message(text: str = "Hola") -> IncomingMessage:
    return IncomingMessage(message_id="wamid.1", sender="34600111222", type="text", text=text)


@pytest.mark.anyio
async def test_text_message_is_answered_by_the_ai():
    sender, responder = FakeSender(), FakeResponder(answer="¡Hola! ¿En qué te ayudo?")

    await handle_message(text_message("Hola"), sender, responder)

    # El agente recibe QUIÉN escribe (para sus herramientas) y QUÉ escribe.
    assert responder.received == [("34600111222", "Hola")]
    assert sender.sent == [("34600111222", "¡Hola! ¿En qué te ayudo?")]


@pytest.mark.anyio
async def test_ai_failure_sends_apology():
    sender, responder = FakeSender(), FakeResponder(fail=True)

    await handle_message(text_message(), sender, responder)

    assert sender.sent == [("34600111222", APOLOGY_MESSAGE)]


@pytest.mark.anyio
async def test_non_text_message_does_not_call_the_ai():
    sender, responder = FakeSender(), FakeResponder()
    audio = IncomingMessage(message_id="wamid.2", sender="34600111222", type="audio")

    await handle_message(audio, sender, responder)

    assert responder.received == []
    assert sender.sent == [("34600111222", NON_TEXT_MESSAGE)]


@pytest.mark.anyio
async def test_send_failure_is_logged_not_raised(caplog):
    # Se ejecuta en segundo plano: una excepción aquí no tendría a quién llegar.
    await handle_message(text_message(), FakeSender(fail=True), FakeResponder())

    assert "No se pudo responder" in caplog.text

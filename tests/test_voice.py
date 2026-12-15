"""Notas de voz → texto con gpt-transcribe y los nombres de la cuenta como keywords."""

from types import SimpleNamespace

import pytest

from app.ai.voice import MAX_KEYWORDS, TRANSCRIBE_PROMPT, TRANSCRIBE_TIMEOUT_SECONDS, VoiceNotes, _keywords
from app.domain.voice import InvalidAudio


class FakeMedia:
    def __init__(self, data: bytes):
        self.data = data
        self.asked: list[str] = []

    async def download_media(self, media_id: str) -> bytes:
        self.asked.append(media_id)
        return self.data


class FakeOpenAI:
    """Sustituye a client.audio.transcriptions.create: guarda la petición y responde un texto fijo."""

    def __init__(self, text: str):
        self.requests: list[dict] = []
        self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=self._create))
        self._text = text

    async def _create(self, **kwargs):
        self.requests.append(kwargs)
        return SimpleNamespace(text=self._text)


class FakeNames:
    """Sustituye al almacén de cuadrantes: nombres fijos o un fallo a propósito."""

    def __init__(self, names: list[str] | None = None, error: Exception | None = None):
        self._names = names or []
        self._error = error
        self.asked: list[str] = []

    async def names(self, user_id: str) -> list[str]:
        self.asked.append(user_id)
        if self._error:
            raise self._error
        return self._names


@pytest.mark.anyio
async def test_voice_note_is_transcribed_with_account_names(make_ogg):
    media, openai = FakeMedia(make_ogg(1.0)), FakeOpenAI("  Sierri, Martín Belda.  ")
    names = FakeNames(["Sierri", "Martín Belda 32"])

    text = await VoiceNotes(openai, media, model="gpt-transcribe", names=names).transcribe("MEDIA_ID", "madre")

    assert text == "Sierri, Martín Belda."
    assert media.asked == ["MEDIA_ID"] and names.asked == ["madre"]
    request = openai.requests[0]
    assert request["model"] == "gpt-transcribe"
    # El audio va como wav (to_wav sigue midiendo la duración y cortando los largos).
    filename, data = request["file"]
    assert filename.endswith(".wav") and data[:4] == b"RIFF"
    assert request["prompt"] == TRANSCRIBE_PROMPT
    # Una nota de 5 min son ~9,6 MB de wav: 30 s (el del cliente) puede no bastar.
    assert request["timeout"] == TRANSCRIBE_TIMEOUT_SECONDS
    assert request["languages"] == ["es"]
    assert request["keywords"] == ["Sierri", "Martín Belda 32"]


@pytest.mark.anyio
async def test_names_with_forbidden_characters_are_dropped(make_ogg):
    # La API rechaza la petición ENTERA si un keyword lleva <, > o saltos de línea.
    openai = FakeOpenAI("hola")
    names = FakeNames(["Sierri", "Ana <b>", "Calle\nSol", "Sierri"])

    await VoiceNotes(openai, FakeMedia(make_ogg(1.0)), model="m", names=names).transcribe("X", "madre")

    assert openai.requests[0]["keywords"] == ["Sierri"]


def test_keywords_are_capped():
    assert len(_keywords([f"Nombre {i}" for i in range(150)])) == MAX_KEYWORDS


@pytest.mark.anyio
async def test_no_names_sends_no_keywords(make_ogg):
    openai = FakeOpenAI("hola")

    await VoiceNotes(openai, FakeMedia(make_ogg(1.0)), model="m", names=FakeNames([])).transcribe("X", "madre")

    request = openai.requests[0]
    assert request["languages"] == ["es"] and "keywords" not in request


@pytest.mark.anyio
async def test_names_failure_still_transcribes_without_keywords(make_ogg, caplog):
    openai = FakeOpenAI("hola")
    names = FakeNames(error=RuntimeError("Postgres caído"))

    text = await VoiceNotes(openai, FakeMedia(make_ogg(1.0)), model="m", names=names).transcribe("X", "madre")

    assert text == "hola"
    assert "keywords" not in openai.requests[0]
    assert "nombres" in caplog.text.lower()  # aviso, sin contenido


@pytest.mark.anyio
async def test_empty_transcription_is_invalid_audio(make_ogg):
    with pytest.raises(InvalidAudio):
        await VoiceNotes(FakeOpenAI("   "), FakeMedia(make_ogg(1.0)), model="m").transcribe("X", "madre")


@pytest.mark.anyio
async def test_transcription_is_not_logged(make_ogg, caplog):
    caplog.set_level("DEBUG")
    names = FakeNames(["Sierri"])

    await VoiceNotes(FakeOpenAI("dato privado"), FakeMedia(make_ogg(1.0)), model="m", names=names).transcribe(
        "X", "madre"
    )

    assert "dato privado" not in caplog.text
    assert "Sierri" not in caplog.text
    assert "Nota de voz" in caplog.text  # solo la duración

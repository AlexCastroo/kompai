"""Notas de voz → texto con un modelo de audio de OpenAI (Hito 12, enfoque B2)."""

import base64
from types import SimpleNamespace

import pytest

from app.ai.voice import VoiceNotes
from app.domain.voice import InvalidAudio


class FakeMedia:
    def __init__(self, data: bytes):
        self.data = data
        self.asked: list[str] = []

    async def download_media(self, media_id: str) -> bytes:
        self.asked.append(media_id)
        return self.data


class FakeOpenAI:
    """Sustituye a client.chat.completions.create: guarda la petición y responde un texto fijo."""

    def __init__(self, text: str | None):
        self.requests: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self._text = text

    async def _create(self, **kwargs):
        self.requests.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self._text))])


@pytest.mark.anyio
async def test_voice_note_is_downloaded_converted_and_transcribed(make_ogg):
    media, openai = FakeMedia(make_ogg(1.0)), FakeOpenAI("  María, asígnale Calle Juanito.  ")

    text = await VoiceNotes(openai, media, model="gpt-audio-mini").transcribe("MEDIA_ID")

    assert text == "María, asígnale Calle Juanito."
    assert media.asked == ["MEDIA_ID"]
    request = openai.requests[0]
    assert request["model"] == "gpt-audio-mini"
    assert request["modalities"] == ["text"]  # que responda con texto, no con voz
    # La orden de transcribir va TAMBIÉN junto al audio: solo en el mensaje de
    # sistema, el modelo a veces respondía a la pregunta del audio en vez de
    # transcribirla (prueba real: "¿Qué tareas tengo para mañana?").
    order, audio = request["messages"][-1]["content"]
    assert order["type"] == "text" and "No respondas" in order["text"]
    # El audio va como wav en base64 (los modelos de audio no aceptan ogg).
    assert audio["type"] == "input_audio"
    assert audio["input_audio"]["format"] == "wav"
    assert base64.b64decode(audio["input_audio"]["data"])[:4] == b"RIFF"
    # Se le pide transcribir literal, no responder al contenido.
    assert "literal" in request["messages"][0]["content"]


@pytest.mark.anyio
async def test_empty_transcription_is_invalid_audio(make_ogg):
    with pytest.raises(InvalidAudio):
        await VoiceNotes(FakeOpenAI("   "), FakeMedia(make_ogg(1.0)), model="m").transcribe("X")


@pytest.mark.anyio
async def test_transcription_is_not_logged(make_ogg, caplog):
    caplog.set_level("DEBUG")
    await VoiceNotes(FakeOpenAI("dato privado"), FakeMedia(make_ogg(1.0)), model="m").transcribe("X")

    assert "dato privado" not in caplog.text
    assert "Nota de voz" in caplog.text  # solo la duración

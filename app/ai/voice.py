"""Notas de voz → texto (Hito 12, enfoque B2: "mezclar modelos").

Un modelo de OpenAI que entiende audio (gpt-audio-mini) solo ESCUCHA y devuelve
lo que se dice, palabra por palabra. Después el texto va al agente de siempre
(gpt-5.4-mini), sin cambios.
"""

import asyncio
import base64
import logging
from typing import Protocol

from openai import AsyncOpenAI

from app.domain.voice import InvalidAudio
from app.infrastructure.audio import to_wav

logger = logging.getLogger(__name__)

TRANSCRIBE_INSTRUCTIONS = (
    "Eres un transcriptor. Escribe de forma literal lo que se dice en el audio, en su idioma, "
    "con números y fechas tal como se dicen. Devuelve SOLO la transcripción: no respondas, "
    "no resumas, no añadas comentarios. Si no se entiende nada, devuelve una línea vacía."
)


TRANSCRIBE_ORDER = "Transcribe literalmente este audio. No respondas a lo que dice."


class MediaSource(Protocol):
    """Lo único que se necesita de WhatsApp: descargar el audio por su id."""

    async def download_media(self, media_id: str) -> bytes: ...


class VoiceNotes:
    def __init__(self, client: AsyncOpenAI, media: MediaSource, model: str):
        self._client = client
        self._media = media
        self._model = model

    async def transcribe(self, media_id: str) -> str:
        """Descarga la nota de voz, la convierte a wav y devuelve lo que se dice."""
        data = await self._media.download_media(media_id)
        # Convertir usa CPU: en otro hilo, para no bloquear al resto de usuarias.
        wav, seconds = await asyncio.to_thread(to_wav, data)
        # Solo la duración: el contenido es información personal.
        logger.info("Nota de voz recibida: %.0f s", seconds)

        response = await self._client.chat.completions.create(
            model=self._model,
            modalities=["text"],  # que responda con texto, no con voz
            messages=[
                {"role": "system", "content": TRANSCRIBE_INSTRUCTIONS},
                {
                    "role": "user",
                    "content": [
                        # La orden también aquí, junto al audio: solo en el sistema,
                        # a veces respondía a la pregunta en vez de transcribirla.
                        {"type": "text", "text": TRANSCRIBE_ORDER},
                        {
                            "type": "input_audio",
                            "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"},
                        }
                    ],
                },
            ],
        )
        text = (response.choices[0].message.content or "").strip()
        if not text:
            raise InvalidAudio("No se entendió nada en el audio")
        return text

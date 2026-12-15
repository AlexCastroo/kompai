"""Notas de voz → texto con un modelo de transcripción (Hito 12, cambiado el 2026-12-15).

gpt-transcribe solo transcribe: no tiene instrucciones de sistema ni puede "responder"
al audio. Se le da contexto (contextual biasing), no órdenes:
- prompt: de qué va el audio (y el estilo en que escribirlo);
- keywords: los nombres de empleadas y edificios de ESA cuenta, para que «Sierri»
  no salga como «cierre»;
- languages: español.
Después el texto va al agente de siempre, sin cambios.

Ver docs/superpowers/specs/2026-12-15-transcripcion-con-nombres-design.md
"""

import asyncio
import logging
from typing import Protocol

from openai import AsyncOpenAI

from app.domain.voice import InvalidAudio
from app.infrastructure.audio import to_wav

logger = logging.getLogger(__name__)

TRANSCRIBE_PROMPT = (
    "Cuadrantes de limpieza de empleadas con sus edificios, importes, limpiezas, trabajos puntuales y horas extra"
)
LANGUAGES = ["es"]
# Una nota de 5 minutos son ~9,6 MB de wav: el tiempo general del cliente (30 s)
# podría no bastar para subirla y transcribirla, y cada reintento la subiría otra vez.
TRANSCRIBE_TIMEOUT_SECONDS = 120.0
MAX_KEYWORDS = 100  # una cuenta tiene unas decenas de nombres: sobra
# La API rechaza la petición ENTERA si un keyword lleva alguno de estos.
_FORBIDDEN = ("<", ">", "\r", "\n")


class MediaSource(Protocol):
    """Lo único que se necesita de WhatsApp: descargar el audio por su id."""

    async def download_media(self, media_id: str) -> bytes: ...


class NameSource(Protocol):
    """De dónde salen los nombres que se esperan oír (el almacén de cuadrantes)."""

    async def names(self, user_id: str) -> list[str]: ...


def _keywords(names: list[str]) -> list[str]:
    """Nombres válidos como keywords: sin caracteres prohibidos, sin repetir, con tope."""
    valid = (n.strip() for n in names if not any(c in n for c in _FORBIDDEN))
    return list(dict.fromkeys(n for n in valid if n))[:MAX_KEYWORDS]


class VoiceNotes:
    def __init__(self, client: AsyncOpenAI, media: MediaSource, model: str, names: NameSource | None = None):
        self._client = client
        self._media = media
        self._model = model
        self._names = names

    async def transcribe(self, media_id: str, account: str) -> str:
        """Descarga la nota de voz, la convierte a wav y devuelve lo que se dice."""
        data = await self._media.download_media(media_id)
        # Convertir usa CPU: en otro hilo, para no bloquear al resto de usuarias.
        # Además mide la duración y corta los audios demasiado largos.
        wav, seconds = await asyncio.to_thread(to_wav, data)
        # Solo la duración: el contenido es información personal.
        logger.info("Nota de voz recibida: %.0f s", seconds)

        context: dict = {"languages": LANGUAGES}
        keywords = _keywords(await self._account_names(account))
        if keywords:  # sin nombres (cuenta nueva) no se envía la clave
            context["keywords"] = keywords

        response = await self._client.audio.transcriptions.create(
            model=self._model,
            file=("nota.wav", wav),  # el SDK necesita un nombre con extensión
            prompt=TRANSCRIBE_PROMPT,
            timeout=TRANSCRIBE_TIMEOUT_SECONDS,
            **context,
        )
        text = (response.text or "").strip()
        if not text:
            raise InvalidAudio("No se entendió nada en el audio")
        return text

    async def _account_names(self, account: str) -> list[str]:
        """Nombres de la cuenta; si no se pueden leer, ninguno (mejor transcribir peor que no transcribir)."""
        if self._names is None:
            return []
        try:
            return await self._names.names(account)
        except Exception as exc:
            # Solo el tipo de error: los nombres son datos personales.
            logger.warning("No se pudieron leer los nombres de la cuenta: %s", type(exc).__name__)
            return []

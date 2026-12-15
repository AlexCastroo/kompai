"""Prueba la transcripción de notas de voz con OpenAI de verdad, sin WhatsApp (Hito 12).

Uso:
    uv run python -m scripts.transcribe_audio nota.ogg      # transcribe un audio tuyo
    uv run python -m scripts.transcribe_audio --demo "María, asígnale Calle Juanito todos los jueves"
    uv run python -m scripts.transcribe_audio nota.ogg --nombres "Sierri,Martín Belda 32"

--nombres hace de los nombres de la cuenta (keywords): compara con y sin ellos.

--demo crea una nota de voz con la voz sintética de OpenAI (en ogg/Opus, como las de
WhatsApp), la guarda en demo.ogg y la transcribe: sirve para comprobar el camino entero.
Usa la OPENAI_API_KEY del .env (cuesta fracciones de céntimo).
"""

import argparse
import asyncio
import sys
from pathlib import Path

from openai import AsyncOpenAI

from app.ai.voice import VoiceNotes
from app.config import get_settings


class StaticNames:
    """Hace del almacén de cuadrantes: los nombres que se pasan con --nombres."""

    def __init__(self, names: list[str]):
        self._names = names

    async def names(self, user_id: str) -> list[str]:
        return self._names


class LocalFile:
    """Hace de WhatsApp: "descarga" el audio de un archivo local."""

    def __init__(self, path: Path):
        self._path = path

    async def download_media(self, media_id: str) -> bytes:
        return self._path.read_bytes()


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows no imprime el 🎤 si no
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("audio", nargs="?", type=Path, help="archivo de audio (ogg, mp3, wav...)")
    parser.add_argument("--demo", metavar="TEXTO", help="crea una nota de voz sintética con este texto")
    parser.add_argument("--nombres", metavar="A,B", help="nombres esperados, separados por comas (keywords)")
    args = parser.parse_args()

    settings = get_settings()
    async with AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value()) as client:
        path = args.audio
        if args.demo:
            path = Path("demo.ogg")
            speech = await client.audio.speech.create(
                model="gpt-4o-mini-tts", voice="coral", input=args.demo, response_format="opus"
            )
            path.write_bytes(speech.content)
            print(f"Audio sintético guardado en {path}")
        if path is None:
            parser.error("indica un archivo de audio o usa --demo")

        names = StaticNames([n for n in (args.nombres or "").split(",") if n.strip()])
        voice = VoiceNotes(client, LocalFile(path), model=settings.openai_audio_model, names=names)
        text = await voice.transcribe("local", "local")
        print(f"🎤 «{text}»")


if __name__ == "__main__":
    asyncio.run(main())

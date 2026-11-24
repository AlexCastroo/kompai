"""Hace una llamada real a OpenAI con el mismo código que usa Kompai, sin WhatsApp.

Sirve para probar el modelo, el system prompt y ver tokens y tiempo.

Uso:
    uv run python -m scripts.ask_ai "Hola, ¿qué día es hoy?"
    uv run python -m scripts.ask_ai --show-prompt "Hola"   # muestra también las instrucciones
"""

import argparse
import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from app.ai.responder import OpenAIResponder, build_instructions
from app.config import get_settings


async def main(text: str, show_prompt: bool) -> None:
    settings = get_settings()

    if show_prompt:
        now = datetime.now(ZoneInfo(settings.timezone))
        print("=== SYSTEM PROMPT ===")
        print(build_instructions(now))
        print()

    # Mismo cliente y mismo responder que usa el servidor.
    async with AsyncOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        timeout=settings.openai_timeout_seconds,
        max_retries=2,
    ) as client:
        responder = OpenAIResponder(
            client=client,
            model=settings.openai_model,
            timezone=settings.timezone,
            max_output_tokens=settings.openai_max_output_tokens,
            reasoning_effort=settings.openai_reasoning_effort,
        )
        print(f"=== TÚ ===\n{text}\n")
        answer = await responder.reply(text)
        print(f"=== KOMPAI ({settings.openai_model}) ===\n{answer}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prueba una llamada real a OpenAI.")
    parser.add_argument("text", help="Mensaje a enviar")
    parser.add_argument("--show-prompt", action="store_true", help="Mostrar el system prompt")
    args = parser.parse_args()

    # Muestra la línea de log del responder (modelo, tokens, tiempo).
    logging.basicConfig(level=logging.INFO, format="LOG: %(message)s")
    for noisy in ("httpx", "httpx2"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    asyncio.run(main(args.text, args.show_prompt))

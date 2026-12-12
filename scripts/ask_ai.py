"""Habla con el agente de Kompai desde la terminal, sin WhatsApp.

Usa el mismo Agent y las mismas herramientas que el servidor. Los logs muestran
cada vuelta del bucle y las herramientas que pide el modelo.

Uso:
    uv run python -m scripts.ask_ai "Hola, ¿qué día es hoy?"       # un solo mensaje
    uv run python -m scripts.ask_ai                                # modo conversación
    uv run python -m scripts.ask_ai --show-prompt "Hola"           # ver el system prompt
    uv run python -m scripts.ask_ai --cuadrantes                   # con los cuadrantes (Hito 14)
    uv run python -m scripts.ask_ai --drive                        # con Google Drive (Hito 15)

Con --cuadrantes, el agente tiene también las herramientas de los cuadrantes y
los guarda en la base de DESARROLLO (DATABASE_URL del .env, usuaria "terminal").
Necesita Docker abierto y las migraciones aplicadas (uv run alembic upgrade head).

En modo conversación, las tareas y el historial se mantienen mientras el script
esté abierto (los almacenes están en memoria). El agente ve los mensajes recientes
de la sesión (memoria a corto plazo, Hito 5): máx. HISTORY_MAX_MESSAGES y reinicio
tras HISTORY_IDLE_HOURS sin escribir, igual que en el servidor.
"""

import argparse
import httpx
import asyncio
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from app.ai.agent import AccountTools, Agent
from app.ai.prompts import build_instructions
from app.config import get_settings
from app.main import make_account_tools
from app.infrastructure.template_store import PostgresTemplateStore
from app.infrastructure.cleaning_store import PostgresCleaningStore
from app.infrastructure.db import make_engine, make_session_factory
from app.infrastructure.conversation_store import InMemoryConversationStore
from app.infrastructure.task_store import InMemoryTaskStore

LOCAL_USER = "terminal"  # user_id para las pruebas desde la terminal


async def main(
    text: str | None, show_prompt: bool, cuadrantes: bool = False, drive: bool = False, account: str | None = None
) -> None:
    settings = get_settings()
    # Con --account, los datos y el Drive son los de esa cuenta (Hito 11).
    user = account or LOCAL_USER

    if show_prompt:
        print("=== SYSTEM PROMPT ===")
        now = datetime.now(ZoneInfo(settings.timezone))
        print(build_instructions(
            now, [], with_cleanings=cuadrantes, with_drive=drive, with_cuadrante=cuadrantes and drive
        ))  # sin tareas: solo el prompt base
        print()

    # Cuadrantes (Hito 14): en la base de desarrollo, no en memoria.
    engine = make_engine(settings.database_url.get_secret_value()) if cuadrantes else None
    cleanings = PostgresCleaningStore(make_session_factory(engine)) if engine else None

    store = InMemoryTaskStore()
    conversations = InMemoryConversationStore(
        max_messages=settings.history_max_messages,
        idle=timedelta(hours=settings.history_idle_hours),
    )
    if drive and not (account and account in settings.kompai_accounts and settings.kompai_accounts[account].has_drive):
        raise SystemExit("--drive necesita --account NOMBRE de una cuenta con Drive en KOMPAI_ACCOUNTS")
    async with httpx.AsyncClient(timeout=30) as http, AsyncOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        timeout=settings.openai_timeout_seconds,
        max_retries=2,
    ) as client:
        templates = PostgresTemplateStore(make_session_factory(engine)) if engine else None
        tools = make_account_tools(settings, http, cleanings, templates)[user] if drive else AccountTools()
        if not cleanings:  # sin --cuadrantes no hay almacén de cuadrantes, así que tampoco PDF
            tools = AccountTools(drive=tools.drive)
        agent = Agent(
            client=client,
            store=store,
            conversations=conversations,
            model=settings.openai_model,
            timezone=settings.timezone,
            max_output_tokens=settings.openai_max_output_tokens,
            reasoning_effort=settings.openai_reasoning_effort,
            cleanings=cleanings,
            # Drive (Hito 15) y PDF (Hito 16, con --cuadrantes y --drive a la vez).
            tools_for=lambda _account: tools,
        )

        async def ask(message: str) -> None:
            answer = await agent.reply(user, message)
            # En el servidor lo hace handle_message tras enviar por WhatsApp;
            # aquí la respuesta "llega" al imprimirla.
            await agent.remember(user, message, answer)
            print(f"\nKOMPAI: {answer}\n")
            pending = await store.list(user, include_done=True)
            print(f"[almacén: {len(pending)} tarea(s)]")
            for t in pending:
                mark = "x" if t.done else " "
                when = " ".join(filter(None, [str(t.due_date or ""), str(t.due_time or "")[:5]]))
                print(f"  [{mark}] #{t.id} {t.title}" + (f" ({when})" if when else ""))
            history = await conversations.recent(user, datetime.now(ZoneInfo(settings.timezone)))
            print(f"[historial: {len(history)} mensaje(s)]")
            print()

        try:
            if text:
                await ask(text)
                return

            print("Modo conversación. Escribe 'salir' para terminar.\n")
            while True:
                try:
                    message = input("TÚ: ").strip()
                except EOFError:  # entrada redirigida desde un archivo: se acabó
                    break
                if message.lower() in {"salir", "exit", "quit"}:
                    break
                if message:
                    await ask(message)
        finally:
            if engine:
                await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Habla con el agente de Kompai.")
    parser.add_argument("text", nargs="?", help="Mensaje (si se omite: modo conversación)")
    parser.add_argument("--show-prompt", action="store_true", help="Mostrar el system prompt")
    parser.add_argument(
        "--cuadrantes", action="store_true", help="Con las herramientas de los cuadrantes (base de desarrollo)"
    )
    parser.add_argument("--drive", action="store_true", help="Con las herramientas de Google Drive (Hito 15)")
    parser.add_argument("--account", help="Cuenta de KOMPAI_ACCOUNTS: sus datos y su Drive (Hito 11)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="LOG: %(message)s")
    for noisy in ("httpx", "httpx2"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    asyncio.run(main(args.text, args.show_prompt, args.cuadrantes, args.drive, args.account))

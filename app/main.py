import logging
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
from fastapi import FastAPI
from openai import AsyncOpenAI

from app.api import health, whatsapp_webhook
from app.application.user_locks import UserLocks
from app.config import get_settings
from app.infrastructure.conversation_store import InMemoryConversationStore
from app.infrastructure.task_store import InMemoryTaskStore

settings = get_settings()
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
# httpx registra cada petición en nivel INFO, incluida la URL. Lo bajamos a
# WARNING para no llenar el log (y no exponer identificadores en las URLs).
for noisy_logger in ("httpx", "httpx2"):  # el SDK de openai usa "httpx2"
    logging.getLogger(noisy_logger).setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Clientes compartidos por toda la app: reutilizan conexiones (más rápido)
    # y se cierran limpiamente al apagar el servidor.
    async with (
        httpx.AsyncClient(timeout=10.0) as http,
        AsyncOpenAI(
            api_key=settings.openai_api_key.get_secret_value(),
            timeout=settings.openai_timeout_seconds,
            max_retries=2,  # reintenta errores temporales (red, 429, 5xx)
        ) as openai_client,
    ):
        app.state.http = http
        app.state.openai = openai_client
        # ⚠️ Tareas en memoria (Hito 4): se pierden al reiniciar el servidor.
        # En la Fase 4 se sustituirá por PostgreSQL.
        app.state.task_store = InMemoryTaskStore()
        # ⚠️ Historial en memoria (Hito 5): también se pierde al reiniciar.
        app.state.conversations = InMemoryConversationStore(
            max_messages=settings.history_max_messages,
            idle=timedelta(hours=settings.history_idle_hours),
        )
        # Un candado por usuaria, compartido por todas las peticiones.
        app.state.user_locks = UserLocks()
        yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(health.router)
app.include_router(whatsapp_webhook.router)

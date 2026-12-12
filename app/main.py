import logging
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
from fastapi import FastAPI
from openai import AsyncOpenAI

from app.ai.cuadrante_tools import CuadranteAccess
from app.ai.drive_tools import DriveAccess
from app.api import health, whatsapp_webhook
from app.application.user_locks import UserLocks
from app.config import Settings, get_settings
from app.infrastructure.cleaning_store import PostgresCleaningStore
from app.infrastructure.conversation_store import PostgresConversationStore
from app.infrastructure.db import check_database, make_engine, make_session_factory
from app.infrastructure.drive_mcp import McpDrive
from app.infrastructure.template_store import PostgresTemplateStore
from app.infrastructure.google_tokens import GoogleTokens
from app.infrastructure.task_store import PostgresTaskStore

settings = get_settings()
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
# httpx registra cada petición en nivel INFO, incluida la URL. Lo bajamos a
# WARNING para no llenar el log (y no exponer identificadores en las URLs).
for noisy_logger in ("httpx", "httpx2"):  # el SDK de openai usa "httpx2"
    logging.getLogger(noisy_logger).setLevel(logging.WARNING)


def make_drive_access(settings: Settings, http: httpx.AsyncClient) -> DriveAccess | None:
    """Drive por MCP (Hito 15), solo si están las cuatro variables de Google."""
    if not settings.drive_enabled:
        return None
    tokens = GoogleTokens(
        http,
        settings.google_client_id,
        settings.google_client_secret.get_secret_value(),
        settings.google_refresh_token.get_secret_value(),
    )
    return DriveAccess(McpDrive.for_google(tokens), settings.drive_root_folder_id)


def make_cuadrante_access(cleanings, templates, drive: DriveAccess | None) -> CuadranteAccess | None:
    """Cuadrante en PDF (Hito 16): solo con Drive, que es donde se sube el PDF."""
    if drive is None:
        return None
    return CuadranteAccess(cleanings, templates, drive)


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
        # Tareas en PostgreSQL (Hito 6): sobreviven a los reinicios.
        # Si no hay base de datos, la app NO arranca (mensaje claro en el log).
        engine = make_engine(settings.database_url.get_secret_value())
        await check_database(engine)
        sessions = make_session_factory(engine)
        app.state.task_store = PostgresTaskStore(sessions)
        # Cuadrantes de limpieza (Hitos 13-14): el agente ofrece sus herramientas.
        app.state.cleaning_store = PostgresCleaningStore(sessions)
        # Google Drive por MCP (Hito 15): None si no está configurado.
        app.state.drive = make_drive_access(settings, http)
        # Cuadrante en PDF con plantilla editable (Hito 16): None sin Drive.
        app.state.cuadrante = make_cuadrante_access(
            app.state.cleaning_store, PostgresTemplateStore(sessions), app.state.drive
        )
        # Historial en PostgreSQL (Hito 7): se guarda todo; al modelo solo le llegan
        # los recientes (tope de mensajes y reinicio por inactividad).
        app.state.conversations = PostgresConversationStore(
            sessions,
            max_messages=settings.history_max_messages,
            idle=timedelta(hours=settings.history_idle_hours),
        )
        # Un candado por usuaria, compartido por todas las peticiones.
        app.state.user_locks = UserLocks()
        try:
            yield
        finally:
            await engine.dispose()  # cierra las conexiones con Postgres al apagar


def api_docs_settings(environment: str) -> dict:
    """En producción se ocultan /docs, /redoc y /openapi.json (Hito 10).

    Son útiles para desarrollar, pero en internet solo darían pistas
    a quien busque puntos de entrada.
    """
    if environment == "production":
        return {"docs_url": None, "redoc_url": None, "openapi_url": None}
    return {}


app = FastAPI(title=settings.app_name, lifespan=lifespan, **api_docs_settings(settings.environment))
app.include_router(health.router)
app.include_router(whatsapp_webhook.router)

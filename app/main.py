import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.api import health, whatsapp_webhook
from app.config import get_settings

settings = get_settings()
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Un único cliente HTTP para toda la app: reutiliza conexiones (más rápido)
    # y se cierra limpiamente al apagar el servidor.
    async with httpx.AsyncClient(timeout=10.0) as http:
        app.state.http = http
        yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(health.router)
app.include_router(whatsapp_webhook.router)

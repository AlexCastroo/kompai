"""Token de acceso de Google a partir del refresh token (Hito 15).

El refresh token se obtiene una vez (scripts/drive_login.py) y no caduca mientras
no se revoque. Con él se pide un token de acceso, que dura una hora; se reutiliza
hasta un minuto antes de caducar.
"""

import asyncio
import logging
import time
from collections.abc import Callable

import httpx

from app.domain.drive import DriveAuthError, DriveError

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
MARGIN_SECONDS = 60  # se renueva un minuto antes, para no usar uno a punto de caducar


class GoogleTokens:
    def __init__(
        self,
        http: httpx.AsyncClient,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._http = http
        self._form = {
            "grant_type": "refresh_token",
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
        }
        self._clock = clock
        self._token: str | None = None
        self._expires_at = 0.0
        # Si llegan varias peticiones con el token caducado, solo una lo renueva.
        self._lock = asyncio.Lock()

    async def access_token(self) -> str:
        async with self._lock:
            if self._token is None or self._clock() >= self._expires_at:
                await self._refresh()
            return self._token

    def invalidate(self) -> None:
        """Descarta el token guardado (Google lo rechazó): el siguiente se pide nuevo."""
        self._token = None

    async def _refresh(self) -> None:
        response = await self._http.post(TOKEN_URL, data=self._form)
        if response.status_code in (400, 401) and _error_code(response) in ("invalid_grant", "invalid_client"):
            # Sin detalles en el log: el cuerpo no trae secretos, pero tampoco hace falta.
            logger.error("Google rechazó el refresh token (%s): hay que volver a dar permiso", _error_code(response))
            raise DriveAuthError("Se perdió el permiso de Google Drive")
        if response.is_error:
            logger.error("Google token endpoint respondió %s", response.status_code)
            raise DriveError("No se pudo conectar con Google")
        body = response.json()
        self._token = body["access_token"]
        self._expires_at = self._clock() + body.get("expires_in", 3600) - MARGIN_SECONDS


def _error_code(response: httpx.Response) -> str | None:
    try:
        return response.json().get("error")
    except ValueError:
        return None

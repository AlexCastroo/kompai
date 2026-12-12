"""Cliente MCP del servidor oficial de Google Drive (Hito 15).

Kompai es el CLIENTE MCP: abre una sesión con el servidor de Google, llama a sus
herramientas (search_files, create_file...) y traduce el resultado a tipos propios.
El modelo nunca ve estas herramientas: usa las de app/ai/drive_tools.py.

Todo por MCP (decisión de la usuaria): nunca se llama a la API REST de Drive.
"""

import base64
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import httpx2
from mcp import Client, types
from mcp.client.streamable_http import streamable_http_client

from app.domain.drive import DriveApprovalRequired, DriveAuthError, DriveError, DriveItem, DriveToolError
from app.infrastructure.google_tokens import GoogleTokens

logger = logging.getLogger(__name__)

# v1self: la versión para programas que no pueden pedir aprobación a una persona.
DRIVE_MCP_URL = "https://drivemcp.googleapis.com/mcp/v1self"
FOLDER_MIME = "application/vnd.google-apps.folder"


def _quote(value: str) -> str:
    """Valor entre comillas simples para las consultas de Drive (escapa \\ y ')."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _item(file: dict) -> DriveItem:
    return DriveItem(
        id=file["id"],
        name=file.get("title", ""),
        is_folder=file.get("mimeType") == FOLDER_MIME,
        modified=file.get("modifiedTime"),
        url=file.get("viewUrl"),
    )


class McpDrive:
    def __init__(self, connect: Callable[[], AbstractAsyncContextManager[Any]]):
        # connect() da "a qué conectarse": en producción, el transporte HTTP con el
        # token; en los tests, el servidor MCP falso (conexión en el mismo proceso).
        self._connect = connect

    @classmethod
    def for_google(
        cls, tokens: GoogleTokens, transport: httpx2.AsyncBaseTransport | None = None
    ) -> "McpDrive":
        """transport: solo para los tests (respuestas HTTP simuladas)."""

        @asynccontextmanager
        async def connect() -> AsyncIterator[Any]:
            token = await tokens.access_token()
            rejected = False

            async def watch(response: httpx2.Response) -> None:
                # El SDK de mcp convierte un 401 en un error genérico: lo vemos aquí.
                nonlocal rejected
                if response.status_code == 401:
                    rejected = True

            async with httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {token}"},
                timeout=30.0,
                event_hooks={"response": [watch]},
                transport=transport,
            ) as http:
                try:
                    yield streamable_http_client(DRIVE_MCP_URL, http_client=http)
                except BaseException:
                    if rejected:
                        # Permiso quitado o token muerto: se descarta y la próxima
                        # llamada pide otro (o recibe invalid_grant → permiso perdido).
                        tokens.invalidate()
                        logger.error("Drive MCP rechazó el token (401)")
                        raise DriveAuthError("Google rechazó el acceso a Drive") from None
                    raise

        return cls(connect)

    # --- Lo que usan las herramientas del agente ---

    async def list_folder(self, folder_id: str) -> list[DriveItem]:
        return await self._search(f"parentId = {_quote(folder_id)} and trashed = false")

    async def find_folder(self, name: str, parent_id: str) -> DriveItem | None:
        found = await self._search(
            f"parentId = {_quote(parent_id)} and title = {_quote(name)} "
            f"and mimeType = {_quote(FOLDER_MIME)} and trashed = false"
        )
        return found[0] if found else None

    async def create_folder(self, name: str, parent_id: str) -> DriveItem:
        # Drive permite nombres repetidos; Kompai no: si ya existe, se reutiliza.
        existing = await self.find_folder(name, parent_id)
        if existing:
            return existing
        return _item(await self._call("create_file", {
            "title": name, "contentMimeType": FOLDER_MIME, "parentId": parent_id,
        }))

    async def ensure_root(self, name: str) -> DriveItem:
        """La carpeta raíz de Kompai en "Mi unidad" (scripts/drive_login.py).

        Con drive.file solo se ven las carpetas que creó Kompai: si ya hay una con
        ese nombre, es la suya y se reutiliza.
        """
        found = await self._search(
            f"title = {_quote(name)} and mimeType = {_quote(FOLDER_MIME)} and trashed = false"
        )
        if found:
            return found[0]
        return _item(await self._call("create_file", {"title": name, "contentMimeType": FOLDER_MIME}))

    async def search(self, text: str, root_id: str) -> list[DriveItem]:
        # "in ancestors": solo lo que cuelga de la carpeta de Kompai, a cualquier profundidad.
        return await self._search(
            f"title contains {_quote(text)} and {_quote(root_id)} in ancestors and trashed = false"
        )

    async def read(self, file_id: str) -> tuple[str, str]:
        result = await self._call("read_file_content", {"fileId": file_id})
        return result.get("title", ""), result.get("fileContent", "")

    async def metadata(self, file_id: str) -> DriveItem:
        return _item(await self._call("get_file_metadata", {"fileId": file_id}))

    async def move(self, file_id: str, new_parent_id: str) -> None:
        """Mueve un archivo o carpeta (update_file).

        Para "borrar", Kompai mueve a su propia Papelera: la prueba real mostró
        que trash_file pide aprobación humana (también en v1self), y Kompai no puede darla.
        """
        await self._call("update_file", {"fileId": file_id, "parentId": new_parent_id})

    async def upload(self, name: str, data: bytes, mime: str, parent_id: str) -> DriveItem:
        """Sube un archivo (lo usará la pieza c para los PDF). Los bytes nunca pasan por el modelo."""
        return _item(await self._call("create_file", {
            "title": name,
            "contentMimeType": mime,
            "base64Content": base64.b64encode(data).decode(),
            "parentId": parent_id,
            "disableConversionToGoogleType": True,  # que un PDF siga siendo PDF
        }))

    # --- Protocolo MCP ---

    async def _search(self, query: str) -> list[DriveItem]:
        result = await self._call("search_files", {"query": query, "pageSize": 100})
        return [_item(f) for f in result.get("files", [])]

    async def _call(self, name: str, arguments: dict) -> dict:
        """Una sesión MCP por llamada: conectar, llamar a la herramienta, cerrar."""
        approval_asked = False

        async def decline(context: Any, params: types.ElicitRequestParams) -> types.ElicitResult:
            # Google pide que una persona apruebe: Kompai no puede, así que rechaza.
            nonlocal approval_asked
            approval_asked = True
            return types.ElicitResult(action="decline")

        try:
            async with self._connect() as target, Client(target, elicitation_callback=decline) as client:
                result = await client.call_tool(name, arguments)
        except DriveError:
            raise
        except Exception as exc:
            # Solo el tipo de error: el mensaje podría llevar nombres de archivos.
            logger.error("Drive MCP %s falló: %s", name, type(exc).__name__)
            raise DriveError("Drive no responde ahora mismo") from exc

        if approval_asked:
            raise DriveApprovalRequired("Google pide confirmar esta acción")
        text = next((b.text for b in result.content if isinstance(b, types.TextContent)), "")
        if result.is_error:
            logger.warning("Drive MCP %s devolvió un error", name)
            raise DriveToolError(text or "Drive devolvió un error")
        if isinstance(result.structured_content, dict):
            return result.structured_content
        return json.loads(text) if text.strip() else {}

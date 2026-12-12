"""Herramientas de Google Drive para el agente (Hito 15).

El modelo no ve las herramientas MCP de Google: ve estas cinco, pequeñas y con
la carpeta "Kompai" como raíz. Por dentro, cada una llama al cliente MCP.
Kompai solo ve lo que crea (permiso drive.file), así que todo vive en su carpeta.
"""

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain.drive import DriveItem, DriveToolError


@dataclass
class DriveAccess:
    store: Any  # McpDrive (o un doble en los tests)
    root_id: str  # la carpeta "Kompai" (DRIVE_ROOT_FOLDER_ID)


def _nullable_id(description: str) -> dict:
    return {"type": ["string", "null"], "description": description}


def _tool(name: str, description: str, properties: dict) -> dict:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
        "strict": True,
    }


DRIVE_TOOL_DEFINITIONS: list[dict] = [
    _tool(
        "drive_list",
        "Lista las carpetas y archivos de una carpeta de Drive.",
        {"folder_id": _nullable_id("id de la carpeta (de otra herramienta), o null para la carpeta Kompai")},
    ),
    _tool(
        "drive_create_folder",
        "Crea una carpeta en Drive. Si ya existe una con ese nombre en el mismo sitio, la devuelve.",
        {
            "name": {"type": "string", "description": "Nombre de la carpeta. Ej: 'Diciembre 2026'"},
            "parent_id": _nullable_id("id de la carpeta donde crearla, o null para la carpeta Kompai"),
        },
    ),
    _tool(
        "drive_search",
        "Busca carpetas y archivos de Kompai en Drive por su nombre (o parte de él).",
        {"text": {"type": "string", "description": "Texto del nombre a buscar"}},
    ),
    _tool(
        "drive_read",
        "Lee el texto de un archivo de Drive (también PDF).",
        {"file_id": {"type": "string", "description": "id del archivo (de drive_list o drive_search)"}},
    ),
    _tool(
        "drive_trash",
        "Manda una carpeta o archivo a la carpeta Papelera de Kompai (se recupera moviéndolo "
        "de vuelta; se vacía a mano en Drive). Devuelve qué ha mandado: dilo en tu respuesta.",
        {"file_id": {"type": "string", "description": "id de la carpeta o archivo"}},
    ),
]


# --- Validación ---

_Id = Field(min_length=1, max_length=200)


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListArgs(_Args):
    folder_id: str | None = None


class CreateFolderArgs(_Args):
    name: str = Field(min_length=1, max_length=200)
    parent_id: str | None = None


class SearchArgs(_Args):
    text: str = Field(min_length=1, max_length=200)


class FileArgs(_Args):
    file_id: str = _Id


# --- Lo que ve el modelo ---


def _item_to_dict(item: DriveItem) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "type": "carpeta" if item.is_folder else "archivo",
        "modified": item.modified,
        "url": item.url,
    }


# --- Ejecución (user_id no se usa: de momento una sola cuenta y carpeta) ---


async def _list(args: ListArgs, user_id: str, drive: DriveAccess) -> dict:
    items = await drive.store.list_folder(args.folder_id or drive.root_id)
    return {"ok": True, "items": [_item_to_dict(i) for i in items]}


async def _create_folder(args: CreateFolderArgs, user_id: str, drive: DriveAccess) -> dict:
    folder = await drive.store.create_folder(args.name.strip(), args.parent_id or drive.root_id)
    return {"ok": True, "folder": _item_to_dict(folder)}


async def _search(args: SearchArgs, user_id: str, drive: DriveAccess) -> dict:
    items = await drive.store.search(args.text.strip(), drive.root_id)
    return {"ok": True, "items": [_item_to_dict(i) for i in items]}


async def _read(args: FileArgs, user_id: str, drive: DriveAccess) -> dict:
    name, content = await drive.store.read(args.file_id)
    return {"ok": True, "name": name, "content": content}


BIN_NAME = "Papelera"


async def _trash(args: FileArgs, user_id: str, drive: DriveAccess) -> dict:
    # La papelera de Google pide aprobación humana (prueba real): Kompai usa la suya,
    # una carpeta "Papelera" dentro de Kompai (decisión de la usuaria).
    if args.file_id == drive.root_id:
        # Sin la carpeta Kompai, Drive dejaría de funcionar hasta repetir drive_login.
        return {"ok": False, "error": "La carpeta Kompai no se puede mandar a la papelera."}
    try:
        item = await drive.store.metadata(args.file_id)
    except DriveToolError:
        # Solo si Google dice que no lo encuentra; sin red o sin permiso, el error sigue
        # su camino (execute_tool da el mensaje correcto).
        return {"ok": False, "error": f"No existe ningún archivo o carpeta con id {args.file_id}"}
    bin_ = await drive.store.create_folder(BIN_NAME, drive.root_id)  # la crea la primera vez
    if args.file_id == bin_.id:
        return {"ok": False, "error": "La Papelera no se puede mandar a sí misma; se vacía a mano en Drive."}
    await drive.store.move(args.file_id, bin_.id)
    kind = "carpeta" if item.is_folder else "archivo"
    return {"ok": True, "trashed": f"{item.name} ({kind})", "moved_to": BIN_NAME}


DRIVE_REGISTRY = {
    "drive_list": (ListArgs, _list),
    "drive_create_folder": (CreateFolderArgs, _create_folder),
    "drive_search": (SearchArgs, _search),
    "drive_read": (FileArgs, _read),
    "drive_trash": (FileArgs, _trash),
}

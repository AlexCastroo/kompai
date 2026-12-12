"""Herramientas del cuadrante en PDF (Hito 16): generar el PDF y retocar la plantilla.

- cuadrante_pdf: datos del mes (código) → plantilla vigente → PDF → Drive.
  El modelo solo da la empleada y el mes; nunca escribe importes.
- plantilla_ver / plantilla_editar / plantilla_deshacer: el diseño es de la
  usuaria; el agente lo ajusta por trozos y cada versión se valida antes de guardarse.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.cleaning_tools import Month, Name
from app.ai.drive_tools import BIN_NAME, DriveAccess
from app.application.cuadrante_data import build_cuadrante
from app.domain.cuadrante import MONTH_NAMES, TemplateInvalid
from app.infrastructure.pdf_render import count_pages, html_to_pdf, render_html, validate_template

logger = logging.getLogger(__name__)

PDF_MIME = "application/pdf"
MAX_TEMPLATE_CHARS = 50_000  # la original ronda 9.000


@dataclass
class CuadranteAccess:
    cleanings: Any  # PostgresCleaningStore
    templates: Any  # PostgresTemplateStore
    drive: DriveAccess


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


CUADRANTE_TOOL_DEFINITIONS: list[dict] = [
    _tool(
        "cuadrante_pdf",
        "Genera el PDF del cuadrante de UNA empleada en un mes con la plantilla de la empresa "
        "y lo sube a Drive (carpeta 'Mes Año' dentro de Kompai; si ya había uno, lo sustituye). "
        "Los datos e importes salen de lo guardado.",
        {
            "employee": {"type": "string", "description": "Nombre de la empleada"},
            "month": {"type": "string", "description": "Mes en formato AAAA-MM. Ej: '2027-01'"},
        },
    ),
    _tool(
        "plantilla_ver",
        "Devuelve el HTML (Jinja2) de la plantilla del cuadrante. Úsala antes de editarla.",
        {},
    ),
    _tool(
        "plantilla_editar",
        "Cambia el diseño de la plantilla del cuadrante buscando y reemplazando trozos exactos "
        "del HTML. Se comprueba antes de guardar (debe seguir funcionando y caber en una página).",
        {
            "edits": {
                "type": "array",
                "description": "Cambios en orden. 'find' debe aparecer exactamente una vez.",
                "items": {
                    "type": "object",
                    "properties": {
                        "find": {"type": "string", "description": "Texto exacto que hay ahora"},
                        "replace": {"type": "string", "description": "Texto nuevo"},
                    },
                    "required": ["find", "replace"],
                    "additionalProperties": False,
                },
            },
            "note": {"type": "string", "description": "Qué cambia, en pocas palabras"},
        },
    ),
    _tool(
        "plantilla_deshacer",
        "Deshace el último cambio de diseño de la plantilla del cuadrante.",
        {},
    ),
]


class _Args(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class PdfArgs(_Args):
    employee: Name
    month: Month


class NoArgs(_Args):
    pass


class Edit(BaseModel):
    find: str = Field(min_length=1)
    replace: str


class EditArgs(_Args):
    edits: list[Edit] = Field(min_length=1, max_length=20)
    note: str = Field(min_length=1, max_length=200)


async def _pdf(args: PdfArgs, user_id: str, access: CuadranteAccess) -> dict:
    view = await access.cleanings.month_view(user_id, args.month)
    data = build_cuadrante(view, args.employee)  # InvalidCleaningData → mensaje claro
    template = await access.templates.current(user_id)
    try:
        html = await asyncio.to_thread(render_html, template, data)  # fuera del bucle de eventos
        pdf = await html_to_pdf(html)
    except TemplateInvalid as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # Chromium
        logger.error("No se pudo generar el PDF del cuadrante: %s", type(exc).__name__)
        return {"ok": False, "error": "No he podido generar el PDF ahora mismo"}

    drive = access.drive
    folder_name = f"{MONTH_NAMES[args.month.month - 1].capitalize()} {args.month.year}"
    file_name = f"{data.employee}.pdf"
    folder = await drive.store.create_folder(folder_name, drive.root_id)
    old = [i for i in await drive.store.list_folder(folder.id) if i.name == file_name and not i.is_folder]
    if old:
        bin_ = await drive.store.create_folder(BIN_NAME, drive.root_id)
        for item in old:
            await drive.store.move(item.id, bin_.id)
    uploaded = await drive.store.upload(file_name, pdf, PDF_MIME, folder.id)

    result = {
        "ok": True,
        "file": {"name": uploaded.name, "folder": folder_name, "url": uploaded.url},
        "replaced": bool(old),
    }
    pages = count_pages(pdf)
    if pages > 1:
        result["aviso"] = f"El cuadrante ocupa {pages} páginas"
    return result


async def _view(args: NoArgs, user_id: str, access: CuadranteAccess) -> dict:
    return {"ok": True, "html": await access.templates.current(user_id)}


async def _edit(args: EditArgs, user_id: str, access: CuadranteAccess) -> dict:
    html = await access.templates.current(user_id)
    try:
        for edit in args.edits:
            times = html.count(edit.find)
            if times == 0:
                raise TemplateInvalid(f"No encuentro: {edit.find[:80]!r}")
            if times > 1:
                raise TemplateInvalid(
                    f"{edit.find[:80]!r} aparece {times} veces; añade más texto alrededor"
                )
            html = html.replace(edit.find, edit.replace)
        if len(html) > MAX_TEMPLATE_CHARS:
            raise TemplateInvalid("La plantilla quedaría demasiado grande")
        await validate_template(html)
    except TemplateInvalid as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # Chromium
        logger.error("No se pudo validar la plantilla: %s", type(exc).__name__)
        return {"ok": False, "error": "No he podido comprobar el diseño ahora mismo; no lo he guardado"}
    version = await access.templates.save(user_id, html, args.note)
    return {"ok": True, "version": version}


async def _undo(args: NoArgs, user_id: str, access: CuadranteAccess) -> dict:
    return {"ok": True, "undone": await access.templates.undo(user_id)}


CUADRANTE_REGISTRY = {
    "cuadrante_pdf": (PdfArgs, _pdf),
    "plantilla_ver": (NoArgs, _view),
    "plantilla_editar": (EditArgs, _edit),
    "plantilla_deshacer": (NoArgs, _undo),
}

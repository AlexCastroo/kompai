"""Herramientas que el modelo puede pedir, y su ejecución controlada por Python.

Dos partes:
1. TOOL_DEFINITIONS: lo que se ENVÍA al modelo (nombre, descripción, JSON Schema).
   El modelo lo lee para decidir cuándo usar cada herramienta y cómo rellenarla.
2. execute_tool(): lo que pasa cuando el modelo PIDE una herramienta.
   Aquí está la frontera de seguridad: nada llega al almacén sin validarse.
"""

import json
import logging
from datetime import date, time

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.cleaning_tools import CLEANING_REGISTRY
from app.ai.cuadrante_tools import CUADRANTE_REGISTRY, CuadranteAccess
from app.ai.drive_tools import DRIVE_REGISTRY, DriveAccess
from app.domain.cleanings import InvalidCleaningData
from app.domain.drive import DriveApprovalRequired, DriveAuthError, DriveError
from app.domain.tasks import Task, TaskStore
from app.infrastructure.cleaning_store import PostgresCleaningStore

logger = logging.getLogger(__name__)

# --- 1. Definiciones que se envían al modelo ---
# "strict": True obliga al modelo a respetar el esquema exacto. Requisitos del
# modo estricto: todas las propiedades en "required" (las opcionales se marcan
# con tipo null) y "additionalProperties": False.

TOOL_DEFINITIONS: list[dict] = [
    {
        "type": "function",
        "name": "create_task",
        "description": (
            "Guarda UNA tarea pendiente de la usuaria. Si menciona varias cosas, "
            "llama a esta herramienta una vez por cada tarea."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Qué hay que hacer, breve. Ej: 'Ir a Correos'",
                },
                "due_date": {
                    "type": ["string", "null"],
                    "description": "Fecha en formato AAAA-MM-DD, o null si no la dice",
                },
                "due_time": {
                    "type": ["string", "null"],
                    "description": "Hora en formato HH:MM (24 h), o null si no la dice",
                },
                "notes": {
                    "type": ["string", "null"],
                    "description": "Detalles extra (qué llevar, con quién...), o null",
                },
            },
            "required": ["title", "due_date", "due_time", "notes"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "get_tasks",
        "description": (
            "Consulta las tareas de la usuaria. Las pendientes ya están en la lista "
            "del final de tus instrucciones: úsala solo para tareas ya completadas "
            "o si esa lista dice que hay más."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "date": {
                    "type": ["string", "null"],
                    "description": "Solo las de esta fecha (AAAA-MM-DD), o null para todas",
                },
                "include_done": {
                    "type": "boolean",
                    "description": "true para incluir también las ya completadas",
                },
            },
            "required": ["date", "include_done"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "complete_task",
        "description": (
            "Marca una tarea como hecha. Necesita su id: tómalo de la lista de tareas "
            "pendientes de tus instrucciones (o de get_tasks si no aparece en ella)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "Id de la tarea"},
            },
            "required": ["task_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "update_task",
        "description": (
            "Cambia datos de una tarea que YA existe (por ejemplo, añadirle la fecha "
            "o cambiar la hora). Úsala en vez de create_task cuando la usuaria se "
            "refiere a una tarea ya apuntada. Necesita su id: tómalo de la lista de tareas "
            "pendientes de tus instrucciones (o de get_tasks si no aparece en ella). "
            "Envía null en los campos que no cambian."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "Id de la tarea"},
                "title": {
                    "type": ["string", "null"],
                    "description": "Nuevo título, o null para no cambiarlo",
                },
                "due_date": {
                    "type": ["string", "null"],
                    "description": "Nueva fecha AAAA-MM-DD, o null para no cambiarla",
                },
                "due_time": {
                    "type": ["string", "null"],
                    "description": "Nueva hora HH:MM (24 h), o null para no cambiarla",
                },
                "notes": {
                    "type": ["string", "null"],
                    "description": "Nuevas notas, o null para no cambiarlas",
                },
            },
            "required": ["task_id", "title", "due_date", "due_time", "notes"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


# --- 2. Validación de argumentos (Pydantic) ---
# Aunque el modo estricto ayuda, NUNCA confiamos en lo que envía el modelo:
# Pydantic comprueba que "2026-11-25" es una fecha real, que el título no está
# vacío, etc. str_strip_whitespace quita los espacios sobrantes.


class CreateTaskArgs(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    due_date: date | None
    due_time: time | None
    notes: str | None = Field(default=None, max_length=500)


class GetTasksArgs(BaseModel):
    # El argumento se llama "date" para el modelo, pero en Python ese nombre
    # chocaría con el tipo date: usamos un alias.
    on_date: date | None = Field(alias="date")
    include_done: bool = False


class CompleteTaskArgs(BaseModel):
    task_id: int


class UpdateTaskArgs(BaseModel):
    # null = "no cambiar" (así el modelo no puede borrar datos sin querer).
    model_config = ConfigDict(str_strip_whitespace=True)

    task_id: int
    title: str | None = Field(default=None, min_length=1, max_length=200)
    due_date: date | None = None
    due_time: time | None = None
    notes: str | None = Field(default=None, max_length=500)


def task_to_dict(task: Task) -> dict:
    """Lo que el modelo ve de una tarea (sin user_id: no le hace falta)."""
    return {
        "id": task.id,
        "title": task.title,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "due_time": task.due_time.strftime("%H:%M") if task.due_time else None,
        "notes": task.notes,
        "done": task.done,
    }


# --- 3. Ejecución ---
# user_id NO viene del modelo: lo pasa el agente a partir del remitente del
# mensaje. Así es imposible que el modelo lea o toque tareas de otra persona.


async def _create_task(args: CreateTaskArgs, user_id: str, store: TaskStore) -> dict:
    task = await store.add(user_id, args.title, args.due_date, args.due_time, args.notes)
    return {"ok": True, "task": task_to_dict(task)}


async def _get_tasks(args: GetTasksArgs, user_id: str, store: TaskStore) -> dict:
    tasks = await store.list(user_id, on_date=args.on_date, include_done=args.include_done)
    return {"ok": True, "tasks": [task_to_dict(t) for t in tasks]}


async def _complete_task(args: CompleteTaskArgs, user_id: str, store: TaskStore) -> dict:
    task = await store.complete(user_id, args.task_id)
    if task is None:
        return {"ok": False, "error": f"No existe ninguna tarea con id {args.task_id}"}
    return {"ok": True, "task": task_to_dict(task)}


async def _update_task(args: UpdateTaskArgs, user_id: str, store: TaskStore) -> dict:
    changes = args.model_dump(exclude={"task_id"}, exclude_none=True)
    if not changes:
        return {"ok": False, "error": "No hay nada que cambiar: indica al menos un campo"}
    task = await store.update(user_id, args.task_id, **changes)
    if task is None:
        return {"ok": False, "error": f"No existe ninguna tarea con id {args.task_id}"}
    return {"ok": True, "task": task_to_dict(task)}


# Registro: nombre → (modelo de validación, función). Solo se ejecuta lo que está aquí.
_REGISTRY = {
    "create_task": (CreateTaskArgs, _create_task),
    "get_tasks": (GetTasksArgs, _get_tasks),
    "complete_task": (CompleteTaskArgs, _complete_task),
    "update_task": (UpdateTaskArgs, _update_task),
}


async def execute_tool(
    name: str,
    arguments: str,
    user_id: str,
    store: TaskStore,
    cleanings: PostgresCleaningStore | None = None,
    drive: DriveAccess | None = None,
    cuadrante: CuadranteAccess | None = None,
) -> dict:
    """Valida y ejecuta una herramienta pedida por el modelo.

    Las de cuadrantes (Hito 14) solo existen si se pasa su almacén (cleanings).
    Nunca lanza excepciones: cualquier problema se devuelve como
    {"ok": False, "error": ...} para que el modelo pueda corregirse
    o explicárselo a la usuaria.
    """
    if name in _REGISTRY:
        args_model, handler = _REGISTRY[name]
        target = store
    elif name in CLEANING_REGISTRY and cleanings is not None:
        args_model, handler = CLEANING_REGISTRY[name]
        target = cleanings
    elif name in DRIVE_REGISTRY and drive is not None:
        args_model, handler = DRIVE_REGISTRY[name]
        target = drive
    elif name in CUADRANTE_REGISTRY and cuadrante is not None:
        args_model, handler = CUADRANTE_REGISTRY[name]
        target = cuadrante
    else:
        return {"ok": False, "error": f"Herramienta desconocida: {name}"}

    try:
        args = args_model.model_validate(json.loads(arguments))
    except json.JSONDecodeError:
        return {"ok": False, "error": "Los argumentos no son JSON válido"}
    except ValidationError as exc:
        # Mensaje corto y útil para el modelo: qué campo falla y por qué.
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        return {"ok": False, "error": f"Argumentos inválidos: {problems}"}

    try:
        return await handler(args, user_id, target)
    except InvalidCleaningData as exc:
        # Error de los datos (nombre que no existe, fila repetida…): el mensaje,
        # en español, es para el modelo. No se registra: lleva nombres.
        return {"ok": False, "error": str(exc)}
    except DriveAuthError:
        logger.error("Drive sin permiso: hay que repetir scripts/drive_login.py")
        return {"ok": False, "error": "He perdido el acceso a Drive; hay que volver a dar permiso."}
    except DriveApprovalRequired:
        return {"ok": False, "error": "Google pide confirmar esta acción; hazlo desde Drive."}
    except DriveError as exc:
        # Mensaje de Drive para el modelo (no se registra: puede llevar nombres).
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception("Error interno ejecutando la herramienta %s", name)
        return {"ok": False, "error": "Error interno al ejecutar la herramienta"}

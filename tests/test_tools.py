import json
from datetime import date, time

from app.ai.tools import TOOL_DEFINITIONS, execute_tool
from app.infrastructure.task_store import InMemoryTaskStore

import pytest

pytestmark = pytest.mark.anyio  # tests asíncronos: el almacén es async

ANA = "34600000001"
LUIS = "34600000002"


async def run(store, name, args, user_id=ANA):
    """Simula lo que hace el agente: el modelo envía los argumentos como texto JSON."""
    return await execute_tool(name, json.dumps(args), user_id=user_id, store=store)


async def test_definitions_expose_the_four_tools_in_strict_mode():
    names = {tool["name"] for tool in TOOL_DEFINITIONS}

    assert names == {"create_task", "get_tasks", "complete_task", "update_task"}
    assert all(tool["strict"] for tool in TOOL_DEFINITIONS)


# --- create_task ---


async def test_create_task_saves_it_for_the_sender():
    store = InMemoryTaskStore()

    result = await run(store, "create_task", {
        "title": "Limpiar la cooperativa", "due_date": "2026-11-25",
        "due_time": "12:00", "notes": "Llevar 4 garrafas de lejía",
    })

    assert result["ok"] is True
    task = (await store.list(ANA))[0]
    assert task.title == "Limpiar la cooperativa"
    assert task.due_date == date(2026, 11, 25)
    assert task.due_time == time(12, 0)
    assert result["task"]["id"] == task.id


async def test_create_task_rejects_invalid_date():
    store = InMemoryTaskStore()

    result = await run(store, "create_task", {
        "title": "Limpiar", "due_date": "el finde", "due_time": None, "notes": None,
    })

    assert result["ok"] is False
    assert "due_date" in result["error"]
    assert await store.list(ANA) == []  # no se guarda nada si la validación falla


async def test_create_task_rejects_empty_title():
    result = await run(InMemoryTaskStore(), "create_task", {
        "title": "   ", "due_date": None, "due_time": None, "notes": None,
    })

    assert result["ok"] is False


# --- get_tasks ---


async def test_get_tasks_filters_by_date():
    store = InMemoryTaskStore()
    await store.add(ANA, "Mañana", due_date=date(2026, 11, 25))
    await store.add(ANA, "Otro día", due_date=date(2026, 11, 30))

    result = await run(store, "get_tasks", {"date": "2026-11-25", "include_done": False})

    assert result["ok"] is True
    assert [t["title"] for t in result["tasks"]] == ["Mañana"]


async def test_get_tasks_never_returns_other_users_tasks():
    store = InMemoryTaskStore()
    await store.add(LUIS, "Secreto de Luis")

    result = await run(store, "get_tasks", {"date": None, "include_done": True}, user_id=ANA)

    assert result["tasks"] == []


# --- complete_task ---


async def test_complete_task_marks_it_done():
    store = InMemoryTaskStore()
    task = await store.add(ANA, "Ir a Correos")

    result = await run(store, "complete_task", {"task_id": task.id})

    assert result["ok"] is True
    assert result["task"]["done"] is True


async def test_complete_task_of_another_user_fails():
    store = InMemoryTaskStore()
    task = await store.add(ANA, "Tarea de Ana")

    result = await run(store, "complete_task", {"task_id": task.id}, user_id=LUIS)

    assert result["ok"] is False
    assert (await store.list(ANA))[0].done is False


# --- errores generales ---


async def test_unknown_tool_returns_error():
    result = await run(InMemoryTaskStore(), "delete_everything", {})

    assert result["ok"] is False
    assert "desconocida" in result["error"]


async def test_malformed_json_returns_error():
    result = await execute_tool("create_task", "{no es json", user_id=ANA, store=InMemoryTaskStore())

    assert result["ok"] is False


async def test_store_exception_becomes_tool_error():
    # Si la base de datos falla (p. ej. Postgres caído), el agente no revienta:
    # el modelo recibe un error y puede disculparse ante la usuaria.
    class BrokenStore(InMemoryTaskStore):
        async def add(self, *args, **kwargs):
            raise ConnectionError("Postgres caído")

    result = await run(BrokenStore(), "create_task", {
        "title": "Ir a Correos", "due_date": None, "due_time": None, "notes": None,
    })

    assert result == {"ok": False, "error": "Error interno al ejecutar la herramienta"}


# --- update_task ---

NO_CHANGES = {"title": None, "due_date": None, "due_time": None, "notes": None}


async def test_update_task_sets_date_and_time_keeping_the_rest():
    store = InMemoryTaskStore()
    task = await store.add(ANA, "Ir al médico", notes="Llevar la tarjeta")

    result = await run(store, "update_task", {
        **NO_CHANGES, "task_id": task.id, "due_date": "2026-11-26", "due_time": "10:00",
    })

    assert result["ok"] is True
    assert result["task"]["due_date"] == "2026-11-26"
    assert (task.title, task.due_time, task.notes) == ("Ir al médico", time(10, 0), "Llevar la tarjeta")


async def test_update_task_rejects_invalid_date():
    store = InMemoryTaskStore()
    task = await store.add(ANA, "Ir al médico")

    result = await run(store, "update_task", {**NO_CHANGES, "task_id": task.id, "due_date": "el jueves"})

    assert result["ok"] is False
    assert "due_date" in result["error"]
    assert task.due_date is None


async def test_update_task_of_another_user_fails():
    store = InMemoryTaskStore()
    task = await store.add(LUIS, "Tarea de Luis")

    result = await run(store, "update_task", {**NO_CHANGES, "task_id": task.id, "title": "Cambiada"}, user_id=ANA)

    assert result["ok"] is False
    assert result["error"] == f"No existe ninguna tarea con id {task.id}"
    assert task.title == "Tarea de Luis"


async def test_update_task_without_changes_fails():
    store = InMemoryTaskStore()
    task = await store.add(ANA, "Ir al médico")

    result = await run(store, "update_task", {**NO_CHANGES, "task_id": task.id})

    assert result["ok"] is False
    assert result["error"] == "No hay nada que cambiar: indica al menos un campo"


def test_tool_descriptions_agree_with_the_pending_list():
    # Hito 9: el prompt dice "usa el id de la lista". Si las descripciones siguieran
    # diciendo "consúltalo con get_tasks", el modelo recibiría órdenes contradictorias.
    descriptions = {tool["name"]: tool["description"] for tool in TOOL_DEFINITIONS}

    for name in ("complete_task", "update_task"):
        assert "lista de tareas pendientes" in descriptions[name]
        assert "consúltalo" not in descriptions[name]
    assert "ya completadas" in descriptions["get_tasks"]
    assert "qué tiene pendiente" not in descriptions["get_tasks"]

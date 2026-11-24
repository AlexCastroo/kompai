import json
from datetime import date, time

from app.ai.tools import TOOL_DEFINITIONS, execute_tool
from app.infrastructure.task_store import InMemoryTaskStore

ANA = "34600000001"
LUIS = "34600000002"


def run(store, name, args, user_id=ANA):
    """Simula lo que hace el agente: el modelo envía los argumentos como texto JSON."""
    return execute_tool(name, json.dumps(args), user_id=user_id, store=store)


def test_definitions_expose_the_three_tools_in_strict_mode():
    names = {tool["name"] for tool in TOOL_DEFINITIONS}

    assert names == {"create_task", "get_tasks", "complete_task"}
    assert all(tool["strict"] for tool in TOOL_DEFINITIONS)


# --- create_task ---


def test_create_task_saves_it_for_the_sender():
    store = InMemoryTaskStore()

    result = run(store, "create_task", {
        "title": "Limpiar la cooperativa", "due_date": "2026-11-25",
        "due_time": "12:00", "notes": "Llevar 4 garrafas de lejía",
    })

    assert result["ok"] is True
    task = store.list(ANA)[0]
    assert task.title == "Limpiar la cooperativa"
    assert task.due_date == date(2026, 11, 25)
    assert task.due_time == time(12, 0)
    assert result["task"]["id"] == task.id


def test_create_task_rejects_invalid_date():
    store = InMemoryTaskStore()

    result = run(store, "create_task", {
        "title": "Limpiar", "due_date": "el finde", "due_time": None, "notes": None,
    })

    assert result["ok"] is False
    assert "due_date" in result["error"]
    assert store.list(ANA) == []  # no se guarda nada si la validación falla


def test_create_task_rejects_empty_title():
    result = run(InMemoryTaskStore(), "create_task", {
        "title": "   ", "due_date": None, "due_time": None, "notes": None,
    })

    assert result["ok"] is False


# --- get_tasks ---


def test_get_tasks_filters_by_date():
    store = InMemoryTaskStore()
    store.add(ANA, "Mañana", due_date=date(2026, 11, 25))
    store.add(ANA, "Otro día", due_date=date(2026, 11, 30))

    result = run(store, "get_tasks", {"date": "2026-11-25", "include_done": False})

    assert result["ok"] is True
    assert [t["title"] for t in result["tasks"]] == ["Mañana"]


def test_get_tasks_never_returns_other_users_tasks():
    store = InMemoryTaskStore()
    store.add(LUIS, "Secreto de Luis")

    result = run(store, "get_tasks", {"date": None, "include_done": True}, user_id=ANA)

    assert result["tasks"] == []


# --- complete_task ---


def test_complete_task_marks_it_done():
    store = InMemoryTaskStore()
    task = store.add(ANA, "Ir a Correos")

    result = run(store, "complete_task", {"task_id": task.id})

    assert result["ok"] is True
    assert result["task"]["done"] is True


def test_complete_task_of_another_user_fails():
    store = InMemoryTaskStore()
    task = store.add(ANA, "Tarea de Ana")

    result = run(store, "complete_task", {"task_id": task.id}, user_id=LUIS)

    assert result["ok"] is False
    assert store.list(ANA)[0].done is False


# --- errores generales ---


def test_unknown_tool_returns_error():
    result = run(InMemoryTaskStore(), "delete_everything", {})

    assert result["ok"] is False
    assert "desconocida" in result["error"]


def test_malformed_json_returns_error():
    result = execute_tool("create_task", "{no es json", user_id=ANA, store=InMemoryTaskStore())

    assert result["ok"] is False

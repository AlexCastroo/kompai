"""Tests del agent loop con un OpenAI FALSO que sigue un guion.

Cada test define qué devuelve "el modelo" en cada vuelta y comprueba que el
agente ejecuta las herramientas, devuelve los resultados y termina bien.
"""

import json
import logging
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from openai.types.responses import ResponseFunctionToolCall

from app.ai.agent import AccountTools, Agent, EmptyResponseError, TooManyTurnsError
from app.domain.conversation import ChatMessage
from app.infrastructure.conversation_store import InMemoryConversationStore
from app.infrastructure.task_store import InMemoryTaskStore

ANA = "34600000001"
MADRID = ZoneInfo("Europe/Madrid")
AFTER = datetime(2026, 11, 24, 9, 6, tzinfo=MADRID)  # justo después de la hora fija del agente


def tool_call(name: str, args: dict, call_id: str) -> ResponseFunctionToolCall:
    """Un function_call real del SDK, como los que devuelve OpenAI."""
    return ResponseFunctionToolCall(
        type="function_call", name=name, arguments=json.dumps(args), call_id=call_id
    )


def model_turn(output=(), text: str = "") -> SimpleNamespace:
    """Una respuesta del modelo: herramientas pedidas (output) y/o texto final."""
    usage = SimpleNamespace(input_tokens=100, output_tokens=20)
    return SimpleNamespace(output=list(output), output_text=text, usage=usage, status="completed")


class ScriptedResponses:
    """Imita client.responses: devuelve las respuestas del guion en orden y guarda cada petición."""

    def __init__(self, *turns):
        self._turns = list(turns)
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        # Copiamos "input" porque el agente sigue añadiéndole elementos después.
        self.calls.append({**kwargs, "input": list(kwargs["input"])})
        return self._turns.pop(0)


def new_history() -> InMemoryConversationStore:
    return InMemoryConversationStore(max_messages=10, idle=timedelta(hours=6))


def make_agent(
    script: ScriptedResponses,
    store: InMemoryTaskStore,
    max_turns: int | None = None,  # None = el valor por defecto del agente
    conversations: InMemoryConversationStore | None = None,
    cleanings=None,
    drive=None,
    cuadrante=None,
    tools_for=None,
) -> Agent:
    return Agent(
        client=SimpleNamespace(responses=script),
        store=store,
        conversations=conversations or new_history(),
        model="gpt-test",
        timezone="Europe/Madrid",
        max_output_tokens=800,
        reasoning_effort="low",
        **({"max_turns": max_turns} if max_turns else {}),
        now=lambda tz: datetime(2026, 11, 24, 9, 5, tzinfo=tz),
        cleanings=cleanings,
        # Drive y PDF son de cada cuenta (Hito 11): aquí, los mismos para todas.
        tools_for=tools_for or (lambda account: AccountTools(drive=drive, cuadrante=cuadrante)),
    )


@pytest.mark.anyio
async def test_plain_answer_needs_a_single_call():
    script = ScriptedResponses(model_turn(text="¡Hola! ¿En qué te ayudo?"))

    answer = await make_agent(script, InMemoryTaskStore()).reply(ANA, "Hola")

    assert answer == "¡Hola! ¿En qué te ayudo?"
    request = script.calls[0]
    assert request["model"] == "gpt-test"
    assert request["input"] == [{"role": "user", "content": "Hola"}]
    assert {t["name"] for t in request["tools"]} == {"create_task", "get_tasks", "complete_task", "update_task"}
    assert request["store"] is False
    # Con store=False hay que pedir el razonamiento cifrado para poder reenviarlo.
    assert request["include"] == ["reasoning.encrypted_content"]
    assert "martes 24 de noviembre de 2026" in request["instructions"]


@pytest.mark.anyio
async def test_tool_call_is_executed_and_result_sent_back():
    store = InMemoryTaskStore()
    call = tool_call(
        "create_task",
        {"title": "Ir a Correos", "due_date": "2026-11-25", "due_time": None, "notes": None},
        call_id="call_1",
    )
    script = ScriptedResponses(
        model_turn(output=[call]),                         # vuelta 1: pide la herramienta
        model_turn(text="Apuntado ✅ Mañana: ir a Correos"),  # vuelta 2: responde
    )

    answer = await make_agent(script, store).reply(ANA, "Mañana tengo que ir a Correos")

    # 1. Python guardó la tarea, y para la usuaria correcta.
    assert [(t.title, t.due_date) for t in await store.list(ANA)] == [("Ir a Correos", date(2026, 11, 25))]
    # 2. La vuelta 2 reenvía la petición del modelo + el resultado, unidos por call_id.
    second_input = script.calls[1]["input"]
    assert second_input[1]["type"] == "function_call"
    assert second_input[1]["call_id"] == "call_1"
    result = second_input[2]
    assert result["type"] == "function_call_output"
    assert result["call_id"] == "call_1"
    assert json.loads(result["output"])["ok"] is True
    # 3. La respuesta final es el texto de la última vuelta.
    assert answer == "Apuntado ✅ Mañana: ir a Correos"


@pytest.mark.anyio
async def test_several_tools_in_the_same_turn():
    store = InMemoryTaskStore()
    calls = [
        tool_call("create_task", {"title": t, "due_date": "2026-11-25", "due_time": None, "notes": None}, f"c{i}")
        for i, t in enumerate(["Limpiar el baño", "Ir a Correos", "Comprar comida"])
    ]
    script = ScriptedResponses(model_turn(output=calls), model_turn(text="Apuntadas las tres ✅"))

    await make_agent(script, store).reply(ANA, "Mañana: baño, Correos y comida")

    assert [t.title for t in await store.list(ANA)] == ["Limpiar el baño", "Ir a Correos", "Comprar comida"]
    outputs = [i for i in script.calls[1]["input"] if i.get("type") == "function_call_output"]
    assert [o["call_id"] for o in outputs] == ["c0", "c1", "c2"]


@pytest.mark.anyio
async def test_tool_error_is_returned_to_the_model():
    store = InMemoryTaskStore()
    bad = tool_call(
        "create_task", {"title": "Limpiar", "due_date": "el finde", "due_time": None, "notes": None}, "c1"
    )
    script = ScriptedResponses(model_turn(output=[bad]), model_turn(text="¿Qué día exactamente?"))

    answer = await make_agent(script, store).reply(ANA, "El finde limpio")

    assert await store.list(ANA) == []
    result = json.loads(script.calls[1]["input"][2]["output"])
    assert result["ok"] is False
    assert answer == "¿Qué día exactamente?"


@pytest.mark.anyio
async def test_stops_after_max_turns():
    # Un modelo que pide herramientas sin parar no puede bloquear al agente.
    endless = [
        model_turn(output=[tool_call("get_tasks", {"date": None, "include_done": False}, f"c{i}")])
        for i in range(3)
    ]
    script = ScriptedResponses(*endless)

    with pytest.raises(TooManyTurnsError):
        await make_agent(script, InMemoryTaskStore(), max_turns=3).reply(ANA, "Hola")

    assert len(script.calls) == 3


@pytest.mark.anyio
async def test_empty_final_answer_raises():
    script = ScriptedResponses(model_turn(text="   "))

    with pytest.raises(EmptyResponseError):
        await make_agent(script, InMemoryTaskStore()).reply(ANA, "Hola")


# --- Historial de conversación (Hito 5) ---


async def history_with_cooperativa() -> InMemoryConversationStore:
    conversations = new_history()
    await conversations.add_messages(ANA, [
        ChatMessage("user", "Mañana a las 12 voy a la cooperativa", datetime(2026, 11, 24, 8, 0, tzinfo=MADRID)),
        ChatMessage("assistant", "Apuntado ✅", datetime(2026, 11, 24, 8, 1, tzinfo=MADRID)),
    ])
    return conversations


@pytest.mark.anyio
async def test_history_goes_before_the_new_message():
    script = ScriptedResponses(model_turn(text="A las 12 😊"))

    agent = make_agent(script, InMemoryTaskStore(), conversations=await history_with_cooperativa())
    await agent.reply(ANA, "¿y a qué hora era?")

    assert script.calls[0]["input"] == [
        {"role": "user", "content": "Mañana a las 12 voy a la cooperativa"},
        {"role": "assistant", "content": "Apuntado ✅"},
        {"role": "user", "content": "¿y a qué hora era?"},
    ]


@pytest.mark.anyio
async def test_reply_does_not_save_history_by_itself():
    # Se guarda DESPUÉS de enviar por WhatsApp (handle_message llama a remember):
    # si el envío falla, el historial no debe tener una respuesta que no llegó.
    conversations = new_history()
    script = ScriptedResponses(model_turn(text="¡Hola!"))

    await make_agent(script, InMemoryTaskStore(), conversations=conversations).reply(ANA, "Hola")

    assert await conversations.recent(ANA, AFTER) == []


@pytest.mark.anyio
async def test_remember_saves_the_exchange():
    conversations = new_history()
    agent = make_agent(ScriptedResponses(), InMemoryTaskStore(), conversations=conversations)

    await agent.remember(ANA, "Hola", "¡Hola!")

    saved = await conversations.recent(ANA, AFTER)
    assert [(m.role, m.text) for m in saved] == [("user", "Hola"), ("assistant", "¡Hola!")]


@pytest.mark.anyio
async def test_tool_calls_are_not_saved_in_history():
    conversations = new_history()
    call = tool_call(
        "create_task",
        {"title": "Ir a Correos", "due_date": "2026-11-25", "due_time": None, "notes": None},
        call_id="call_1",
    )
    script = ScriptedResponses(
        model_turn(output=[call]),
        model_turn(text="Apuntado ✅ Mañana: ir a Correos"),
    )

    agent = make_agent(script, InMemoryTaskStore(), conversations=conversations)
    answer = await agent.reply(ANA, "Mañana tengo que ir a Correos")
    await agent.remember(ANA, "Mañana tengo que ir a Correos", answer)

    # Solo el texto: ni la petición de herramienta ni su resultado.
    saved = await conversations.recent(ANA, AFTER)
    assert [(m.role, m.text) for m in saved] == [
        ("user", "Mañana tengo que ir a Correos"),
        ("assistant", "Apuntado ✅ Mañana: ir a Correos"),
    ]


@pytest.mark.anyio
async def test_nothing_is_saved_when_the_ai_fails():
    conversations = new_history()
    script = ScriptedResponses(model_turn(text="   "))

    with pytest.raises(EmptyResponseError):
        await make_agent(script, InMemoryTaskStore(), conversations=conversations).reply(ANA, "Hola")

    assert await conversations.recent(ANA, AFTER) == []


@pytest.mark.anyio
async def test_history_size_is_logged_without_content(caplog):
    caplog.set_level(logging.INFO)
    script = ScriptedResponses(model_turn(text="Vale"))

    agent = make_agent(script, InMemoryTaskStore(), conversations=await history_with_cooperativa())
    await agent.reply(ANA, "secreto")

    assert "Historial mensajes=2 tope=no" in caplog.text
    assert "secreto" not in caplog.text
    assert ANA not in caplog.text


# --- Tareas pendientes en el contexto (Hito 9) ---


@pytest.mark.anyio
async def test_pending_tasks_are_in_the_instructions():
    store = InMemoryTaskStore()
    await store.add(ANA, "Ir a Correos", due_date=date(2026, 11, 25))
    script = ScriptedResponses(model_turn(text="Tienes que ir a Correos"))

    await make_agent(script, store).reply(ANA, "¿Qué tengo pendiente?")

    assert "Ir a Correos" in script.calls[0]["instructions"]


@pytest.mark.anyio
async def test_pending_tasks_are_refreshed_every_turn():
    # Lo que se crea en la vuelta 1 ya aparece en la lista de la vuelta 2.
    store = InMemoryTaskStore()
    call = tool_call(
        "create_task",
        {"title": "Ir a Correos", "due_date": "2026-11-25", "due_time": None, "notes": None},
        call_id="call_1",
    )
    script = ScriptedResponses(model_turn(output=[call]), model_turn(text="Apuntado ✅"))

    await make_agent(script, store).reply(ANA, "Mañana tengo que ir a Correos")

    assert "Ir a Correos" not in script.calls[0]["instructions"]
    assert "Ir a Correos" in script.calls[1]["instructions"]


@pytest.mark.anyio
async def test_pending_count_is_logged_without_content(caplog):
    store = InMemoryTaskStore()
    await store.add(ANA, "Secreto")
    script = ScriptedResponses(model_turn(text="Vale"))

    with caplog.at_level(logging.INFO):
        await make_agent(script, store).reply(ANA, "Hola")

    assert "Tareas en contexto=1" in caplog.text
    assert "Secreto" not in caplog.text


# --- Hito 14: herramientas de los cuadrantes ---


class FakeCleanings:
    """Almacén de cuadrantes mínimo: solo lo que usa get_month."""

    async def month_view(self, user_id, month):
        from app.domain.cleanings import MonthView

        return MonthView(month, [], [], [], [], [])


@pytest.mark.anyio
async def test_agent_without_cleanings_offers_only_task_tools():
    from app.ai.tools import TOOL_DEFINITIONS

    script = ScriptedResponses(model_turn(text="Hola"))

    await make_agent(script, InMemoryTaskStore()).reply(ANA, "Hola")

    assert script.calls[0]["tools"] == TOOL_DEFINITIONS
    assert "Noviembre 2026 —" not in script.calls[0]["instructions"]


@pytest.mark.anyio
async def test_agent_with_cleanings_offers_cleaning_tools_and_runs_them():
    call = tool_call("get_month", {"month": "2026-11"}, call_id="call_1")
    script = ScriptedResponses(model_turn(output=[call]), model_turn(text="Nada apuntado"))
    agent = make_agent(script, InMemoryTaskStore(), cleanings=FakeCleanings())

    answer = await agent.reply(ANA, "¿Qué hay en noviembre?")

    assert "get_month" in {t["name"] for t in script.calls[0]["tools"]}
    assert "Noviembre 2026 —" in script.calls[0]["instructions"]
    result = script.calls[1]["input"][-1]
    assert result["type"] == "function_call_output"
    assert json.loads(result["output"])["ok"] is True
    assert answer == "Nada apuntado"


@pytest.mark.anyio
async def test_default_turns_allow_a_full_assignment():
    # Revisión del Hito 14: una asignación completa (alta de empleada, de edificio,
    # cuota, limpiezas y consulta) son 5 vueltas con herramientas + la respuesta.
    # Con un tope de 5, todo quedaba guardado pero la usuaria recibía un error.
    turns = [
        model_turn(output=[tool_call("get_tasks", {"date": None, "include_done": False}, f"c{i}")])
        for i in range(6)
    ]
    script = ScriptedResponses(*turns, model_turn(text="Hecho"))

    answer = await make_agent(script, InMemoryTaskStore()).reply(ANA, "Asígnale…")

    assert answer == "Hecho"


# --- Drive (Hito 15) ---


@pytest.mark.anyio
async def test_agent_without_drive_does_not_offer_drive_tools():
    script = ScriptedResponses(model_turn(text="Hola"))

    await make_agent(script, InMemoryTaskStore()).reply(ANA, "Hola")

    assert not any(t["name"].startswith("drive_") for t in script.calls[0]["tools"])
    assert "drive_list" not in script.calls[0]["instructions"]


@pytest.mark.anyio
async def test_agent_with_drive_offers_drive_tools():
    from app.ai.drive_tools import DriveAccess

    script = ScriptedResponses(model_turn(text="Hola"))

    await make_agent(script, InMemoryTaskStore(), drive=DriveAccess(object(), "ROOT")).reply(ANA, "Hola")

    names = {t["name"] for t in script.calls[0]["tools"]}
    assert {"drive_list", "drive_create_folder", "drive_search", "drive_read", "drive_trash"} <= names
    assert "drive_list" in script.calls[0]["instructions"]


# --- Cuadrante en PDF (Hito 16) ---


@pytest.mark.anyio
async def test_agent_with_cuadrante_offers_its_tools():
    from app.ai.cuadrante_tools import CuadranteAccess

    script = ScriptedResponses(model_turn(text="Hola"))
    access = CuadranteAccess(object(), object(), object())

    await make_agent(script, InMemoryTaskStore(), cuadrante=access).reply(ANA, "Hola")

    names = {t["name"] for t in script.calls[0]["tools"]}
    assert {"cuadrante_pdf", "plantilla_ver", "plantilla_editar", "plantilla_deshacer"} <= names
    assert "cuadrante_pdf" in script.calls[0]["instructions"]


@pytest.mark.anyio
async def test_agent_without_cuadrante_does_not_offer_its_tools():
    script = ScriptedResponses(model_turn(text="Hola"))

    await make_agent(script, InMemoryTaskStore()).reply(ANA, "Hola")

    assert not any(t["name"].startswith(("cuadrante_", "plantilla_")) for t in script.calls[0]["tools"])


# --- Drive por cuenta (Hito 11) ---


@pytest.mark.anyio
async def test_agent_offers_drive_only_to_accounts_with_drive():
    from app.ai.drive_tools import DriveAccess

    script = ScriptedResponses(model_turn(text="Hola"), model_turn(text="Hola"))
    alex_drive = DriveAccess(object(), "ROOT")
    agent = make_agent(
        script,
        InMemoryTaskStore(),
        tools_for=lambda account: AccountTools(drive=alex_drive) if account == "alex" else AccountTools(),
    )

    await agent.reply("alex", "Hola")
    await agent.reply("madre", "Hola")

    assert "drive_list" in {t["name"] for t in script.calls[0]["tools"]}
    assert "drive_list" not in {t["name"] for t in script.calls[1]["tools"]}
    assert "drive_list" not in script.calls[1]["instructions"]

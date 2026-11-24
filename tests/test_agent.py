"""Tests del agent loop con un OpenAI FALSO que sigue un guion.

Cada test define qué devuelve "el modelo" en cada vuelta y comprueba que el
agente ejecuta las herramientas, devuelve los resultados y termina bien.
"""

import json
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from openai.types.responses import ResponseFunctionToolCall

from app.ai.agent import Agent, EmptyResponseError, TooManyTurnsError
from app.infrastructure.task_store import InMemoryTaskStore

ANA = "34600000001"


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


def make_agent(script: ScriptedResponses, store: InMemoryTaskStore, max_turns: int = 5) -> Agent:
    return Agent(
        client=SimpleNamespace(responses=script),
        store=store,
        model="gpt-test",
        timezone="Europe/Madrid",
        max_output_tokens=800,
        reasoning_effort="low",
        max_turns=max_turns,
        now=lambda tz: datetime(2026, 11, 24, 9, 5, tzinfo=tz),
    )


@pytest.mark.anyio
async def test_plain_answer_needs_a_single_call():
    script = ScriptedResponses(model_turn(text="¡Hola! ¿En qué te ayudo?"))

    answer = await make_agent(script, InMemoryTaskStore()).reply(ANA, "Hola")

    assert answer == "¡Hola! ¿En qué te ayudo?"
    request = script.calls[0]
    assert request["model"] == "gpt-test"
    assert request["input"] == [{"role": "user", "content": "Hola"}]
    assert {t["name"] for t in request["tools"]} == {"create_task", "get_tasks", "complete_task"}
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
    assert [(t.title, t.due_date) for t in store.list(ANA)] == [("Ir a Correos", date(2026, 11, 25))]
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

    assert [t.title for t in store.list(ANA)] == ["Limpiar el baño", "Ir a Correos", "Comprar comida"]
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

    assert store.list(ANA) == []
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

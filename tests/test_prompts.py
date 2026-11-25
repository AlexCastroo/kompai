from datetime import datetime
from zoneinfo import ZoneInfo

from app.ai.prompts import build_instructions

MADRID = ZoneInfo("Europe/Madrid")
NOW = datetime(2026, 11, 24, 9, 5, tzinfo=MADRID)


def test_instructions_include_spanish_date_and_time():
    instructions = build_instructions(NOW)

    assert "Kompai" in instructions
    assert "martes 24 de noviembre de 2026" in instructions
    assert "09:05" in instructions
    assert "Europe/Madrid" in instructions


def test_instructions_explain_how_to_use_the_tools():
    instructions = build_instructions(NOW)

    for tool in ("create_task", "get_tasks", "complete_task", "update_task"):
        assert tool in instructions


def test_instructions_only_allow_confirming_after_tool_success():
    # Lección del Hito 3: el modelo decía "apuntado" sin guardar nada.
    instructions = build_instructions(NOW)

    assert "Solo di que algo está apuntado o completado si la herramienta respondió ok" in instructions


def test_instructions_say_it_sees_recent_messages():
    # Hito 5: ya hay historial, así que el prompt no puede decir lo contrario.
    instructions = build_instructions(NOW)

    assert "No recuerdas los mensajes anteriores" not in instructions
    assert "Ves los mensajes recientes de la conversación" in instructions


def test_instructions_say_to_update_instead_of_duplicating():
    # Visto en la prueba real del Hito 5: "el jueves a las 10" creaba una 2ª tarea.
    instructions = build_instructions(NOW)

    assert "usa update_task; no crees otra" in instructions

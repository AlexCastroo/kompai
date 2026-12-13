from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from app.ai.prompts import build_instructions
from app.domain.tasks import Task

MADRID = ZoneInfo("Europe/Madrid")
NOW = datetime(2026, 11, 24, 9, 5, tzinfo=MADRID)


def test_instructions_include_spanish_date_and_time():
    instructions = build_instructions(NOW, [])

    assert "Kompai" in instructions
    assert "martes 24 de noviembre de 2026" in instructions
    assert "09:05" in instructions
    assert "Europe/Madrid" in instructions


def test_instructions_explain_how_to_use_the_tools():
    instructions = build_instructions(NOW, [])

    for tool in ("create_task", "get_tasks", "complete_task", "update_task"):
        assert tool in instructions


def test_instructions_only_allow_confirming_after_tool_success():
    # Lección del Hito 3: el modelo decía "apuntado" sin guardar nada.
    instructions = build_instructions(NOW, [])

    assert "Solo di que algo está apuntado o completado si la herramienta respondió ok" in instructions


def test_instructions_say_it_sees_recent_messages():
    # Hito 5: ya hay historial, así que el prompt no puede decir lo contrario.
    instructions = build_instructions(NOW, [])

    assert "No recuerdas los mensajes anteriores" not in instructions
    assert "Ves los mensajes recientes de la conversación" in instructions


def test_instructions_say_to_update_instead_of_duplicating():
    # Visto en la prueba real del Hito 5: "el jueves a las 10" creaba una 2ª tarea.
    instructions = build_instructions(NOW, [])

    assert "update_task; no crees otra" in instructions


# --- Hito 9: tareas pendientes en el contexto ---


def task(id: int, title: str, **fields) -> Task:
    return Task(id=id, user_id="34600000001", title=title, **fields)


def test_pending_tasks_go_at_the_end():
    pending = [
        task(3, "Ir a la cooperativa", due_date=date(2026, 11, 25), due_time=time(12, 0)),
        task(5, "Llamar al fontanero"),
    ]

    instructions = build_instructions(NOW, pending)

    assert "Tareas pendientes ahora (2):" in instructions
    assert "- #3 Ir a la cooperativa · miércoles 2026-11-25 · 12:00" in instructions
    assert "- #5 Llamar al fontanero · sin fecha" in instructions
    # Al final: es lo que cambia en cada llamada (prompt caching en el futuro).
    assert instructions.rstrip().endswith("sin fecha")


def test_notes_are_included():
    pending = [task(1, "Ir al médico", due_date=date(2026, 11, 26), notes="Llevar la tarjeta")]

    assert "- #1 Ir al médico · jueves 2026-11-26 · notas: Llevar la tarjeta" in build_instructions(NOW, pending)


def test_no_pending_tasks():
    assert "Tareas pendientes ahora: ninguna." in build_instructions(NOW, [])


def test_pending_list_is_capped():
    pending = [task(i, f"Tarea {i}") for i in range(1, 36)]

    instructions = build_instructions(NOW, pending)

    assert sum(line.startswith("- #") for line in instructions.splitlines()) == 30
    assert "- #30 Tarea 30" in instructions and "- #31 " not in instructions
    assert "Hay 5 más: usa get_tasks para verlas." in instructions


def test_task_text_cannot_break_the_prompt():
    # Un título con llaves rompería str.format; con salto de línea, el formato de la lista.
    instructions = build_instructions(NOW, [task(1, "Comprar {pan}\nY leche")])

    assert "- #1 Comprar {pan} Y leche · sin fecha" in instructions


def test_instructions_explain_ids_come_from_the_list():
    instructions = build_instructions(NOW, [])

    assert "usa el id de la lista" in instructions
    assert "averigua su id con get_tasks" not in instructions


def test_empty_list_is_trustworthy():
    # Visto con token_lab: con la lista vacía, el modelo pedía get_tasks "por si acaso".
    instructions = build_instructions(NOW, [])

    assert "Si la lista dice «ninguna», no tiene nada pendiente" in instructions


# --- Hito 14: cuadrantes (reglas y calendario) ---


def test_calendar_section_current_and_next_month():
    from app.ai.prompts import calendar_section

    calendar = calendar_section(NOW)

    assert "Noviembre 2026 — lunes: 2, 9, 16, 23, 30" in calendar
    assert "jueves: 5, 12, 19, 26" in calendar
    assert "Diciembre 2026 — lunes: 7, 14, 21, 28" in calendar
    assert "jueves: 3, 10, 17, 24, 31" in calendar


def test_calendar_crosses_year():
    from app.ai.prompts import calendar_section

    lines = calendar_section(datetime(2026, 12, 10, 9, 0, tzinfo=MADRID)).splitlines()

    assert lines[-1].startswith("Enero 2027 — lunes: 4, 11, 18, 25")


def test_cleaning_rules_only_when_enabled():
    with_cleanings = build_instructions(NOW, [], with_cleanings=True)

    assert "get_month" in with_cleanings
    assert "Noviembre 2026 —" in with_cleanings
    assert "get_month" not in build_instructions(NOW, [])
    assert "Noviembre 2026 —" not in build_instructions(NOW, [])


def test_tasks_stay_at_the_end_with_cleanings():
    instructions = build_instructions(NOW, [], with_cleanings=True)

    assert instructions.endswith("Tareas pendientes ahora: ninguna.")


def test_assigning_with_weekdays_saves_the_cleanings_too():
    # Prueba real (Hito 14): con "todos los jueves por 130 €/mes" el modelo puso la
    # cuota pero NO apuntó los jueves. La regla tiene que decir las dos cosas.
    instructions = build_instructions(NOW, [], with_cleanings=True)

    assert "set_monthly_fee" in instructions
    assert "add_cleanings" in instructions


def test_drive_rules_only_when_enabled():
    with_drive = build_instructions(NOW, [], with_drive=True)
    without = build_instructions(NOW, [])

    assert "drive_list" in with_drive and "Papelera" in with_drive
    assert "30 días" not in with_drive  # no es la papelera de Google
    assert "drive_list" not in without


def test_cuadrante_rules_only_when_enabled_and_tasks_stay_last():
    with_rules = build_instructions(NOW, [task(1, "Comprar lejía")], with_cuadrante=True)
    without = build_instructions(NOW, [])

    assert "cuadrante_pdf" in with_rules and "plantilla_editar" in with_rules
    assert "cuadrante_pdf" not in without
    assert with_rules.index("cuadrante_pdf") < with_rules.index("Comprar lejía")


def test_cleaning_rules_explain_extra_work():
    rules = build_instructions(NOW, [], with_cleanings=True)

    assert "add_extra_work" in rules
    assert "no lo calcules con las horas" in rules

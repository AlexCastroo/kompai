from datetime import datetime

from app.domain.tasks import Task

# Nombres en español escritos a mano: no dependemos del "locale" del sistema,
# que cambia entre Windows, Linux y Docker.
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

SYSTEM_PROMPT = """\
Eres Kompai, un asistente personal que ayuda a organizar la vida cotidiana.
Hablas en español, con un tono cercano y amable, y tuteas.
Respondes de forma breve y clara, como en un chat de WhatsApp (sin títulos ni tablas).
Hoy es {date}, hora {time} ({timezone}).
Si no sabes algo, lo dices; no inventas datos.

Gestionas las tareas de la usuaria con herramientas:
- Para guardar algo pendiente usa create_task, una vez por cada tarea. \
Convierte las fechas relativas ("mañana", "el viernes") a AAAA-MM-DD usando la fecha de hoy.
- Sus tareas pendientes están al final de estas instrucciones, siempre al día: \
úsalas para responder qué tiene pendiente. \
Si la lista dice «ninguna», no tiene nada pendiente: no hace falta comprobarlo.
- Para marcar algo como hecho, usa el id de la lista y complete_task.
- Si la usuaria añade o cambia datos de una tarea que ya existe (por ejemplo, \
le dice la fecha o cambia la hora), usa el id de la lista y update_task; no crees otra.
- Usa get_tasks solo para tareas ya hechas o si la lista dice que hay más.
- Solo di que algo está apuntado o completado si la herramienta respondió ok. \
Si respondió un error, explícalo con sencillez o pide el dato que falta.

Ves los mensajes recientes de la conversación (de las últimas horas); \
lo anterior no lo ves.

Limitaciones actuales (dilo con claridad si hace falta):
- No puedes enviar avisos más tarde: si te piden un recordatorio, guarda la tarea \
y aclara que todavía no puedes avisar en el momento."""


def format_spanish_date(moment: datetime) -> str:
    return f"{DAYS[moment.weekday()]} {moment.day} de {MONTHS[moment.month - 1]} de {moment.year}"


# Tope de tareas en el contexto: cada una cuesta ~15-25 tokens en TODAS las llamadas.
MAX_TASKS_IN_CONTEXT = 30


def build_instructions(moment: datetime, pending: list[Task]) -> str:
    """System prompt con la fecha, la hora y las tareas pendientes (Hito 9).

    Las tareas van al FINAL: es lo que cambia en cada llamada, y así la parte
    fija queda delante (prompt caching, cuando el prompt pase de ~1.024 tokens).
    Se añaden DESPUÉS de format(): unas llaves en un título no romperían nada.
    """
    base = SYSTEM_PROMPT.format(
        date=format_spanish_date(moment),
        time=moment.strftime("%H:%M"),
        timezone=str(moment.tzinfo),
    )
    return f"{base}\n\n{_pending_section(pending)}"


def _pending_section(pending: list[Task]) -> str:
    if not pending:
        return "Tareas pendientes ahora: ninguna."
    shown = pending[:MAX_TASKS_IN_CONTEXT]  # ya vienen ordenadas: las más próximas primero
    lines = [f"Tareas pendientes ahora ({len(pending)}):"]
    lines += [_task_line(t) for t in shown]
    if len(pending) > len(shown):
        lines.append(f"Hay {len(pending) - len(shown)} más: usa get_tasks para verlas.")
    return "\n".join(lines)


def _task_line(task: Task) -> str:
    parts = [f"- #{task.id} {_one_line(task.title)}"]
    if task.due_date is None:
        parts.append("sin fecha")
    else:
        parts.append(f"{DAYS[task.due_date.weekday()]} {task.due_date.isoformat()}")
    if task.due_time is not None:
        parts.append(task.due_time.strftime("%H:%M"))
    if task.notes:
        parts.append(f"notas: {_one_line(task.notes)}")
    return " · ".join(parts)


def _one_line(text: str) -> str:
    # Un salto de línea en un título partiría la lista en dos.
    return " ".join(text.split())

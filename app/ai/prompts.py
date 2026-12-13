from datetime import datetime, timedelta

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


# Reglas de los cuadrantes (Hito 14): solo si el agente tiene sus herramientas.
CLEANING_RULES = """\
También gestionas los cuadrantes de limpieza de la usuaria (empleadas, edificios, \
limpiezas, cuotas mensuales, horas extra, otros trabajos y notas o ajustes) con sus herramientas:
- Guarda directamente lo que te diga, sin pedir confirmación, y responde con un \
resumen breve de lo guardado. Si no dice el mes, usa el actual y nómbralo.
- Excepción: antes de add_employee o add_building pregunta si es nueva, salvo que \
lo haya dicho claramente ("ha entrado Marta").
- Asignar un edificio a una empleada con sus días ("María, Calle Juanito, todos \
los jueves, 130 €/mes") son DOS cosas: la cuota con set_monthly_fee (si es mensual) \
Y las limpiezas de esos días del mes con add_cleanings. Sin las limpiezas, el \
cuadrante queda vacío.
- Para días de la semana ("todos los jueves") copia los días del calendario de \
abajo; no los calcules.
- Horas extra y otros trabajos (fecha, edificio o motivo, importe; en horas extra también las horas) → add_extra_work. El importe lo dice la usuaria: si falta, pregúntalo; no lo calcules con las horas. Un ajuste del mes sin fecha (plus o descuento) → add_note.
- Nunca sumes importes: los totales te los da get_month.
- Para corregir: get_month (para ver los ids), delete_entry y vuelve a añadir."""


def format_spanish_date(moment: datetime) -> str:
    return f"{DAYS[moment.weekday()]} {moment.day} de {MONTHS[moment.month - 1]} de {moment.year}"


# Tope de tareas en el contexto: cada una cuesta ~15-25 tokens en TODAS las llamadas.
MAX_TASKS_IN_CONTEXT = 30


DRIVE_RULES = """También trabajas con Google Drive mediante sus herramientas (drive_list, drive_create_folder, drive_search, drive_read, drive_trash):
- Todo vive dentro de la carpeta "Kompai": solo ves lo que has creado tú.
- Usa siempre los ids que te devuelven las herramientas; nunca te los inventes. Para "la carpeta X", búscala antes con drive_list o drive_search.
- Crea y manda a la papelera sin pedir confirmación. drive_trash lo mueve a la carpeta Papelera de Kompai: después, di qué has movido (se recupera moviéndolo de vuelta; la Papelera se vacía a mano desde Drive).
- Si te piden el enlace de algo, da su url."""


CUADRANTE_RULES = """Cuadrantes en PDF (cuadrante_pdf, plantilla_ver, plantilla_editar, plantilla_deshacer):
- Para cualquier PDF de un cuadrante usa cuadrante_pdf: uno por empleada. Si piden "los cuadrantes de enero", haz uno por cada empleada con datos ese mes.
- No inventes ni calcules importes: salen de lo guardado. Después, da el enlace del PDF.
- Solo cambia el diseño si te lo piden: primero plantilla_ver, luego cambios pequeños con plantilla_editar (trozos exactos del HTML), y di qué has cambiado. Si falla, explica el motivo.
- "Deshaz el cambio de diseño" → plantilla_deshacer."""


def build_instructions(
    moment: datetime,
    pending: list[Task],
    with_cleanings: bool = False,
    with_drive: bool = False,
    with_cuadrante: bool = False,
) -> str:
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
    sections = [base]
    if with_cleanings:
        # Reglas (fijas) y calendario (cambia cada día) antes de las tareas, que
        # son lo que más cambia y siguen al final.
        sections += [CLEANING_RULES, calendar_section(moment)]
    if with_drive:
        sections.append(DRIVE_RULES)
    if with_cuadrante:
        sections.append(CUADRANTE_RULES)
    sections.append(_pending_section(pending))
    return "\n\n".join(sections)


def calendar_section(moment: datetime) -> str:
    """Días de cada día de la semana, este mes y el siguiente (Hito 14).

    El modelo COPIA de aquí "todos los jueves" en vez de calcularlo (los
    modelos se equivocan a veces con los días de la semana).
    """
    first = moment.date().replace(day=1)
    following = (first + timedelta(days=32)).replace(day=1)
    lines = ["Calendario:"]
    for month_start in (first, following):
        by_weekday: dict[int, list[int]] = {}
        day = month_start
        while day.month == month_start.month:
            by_weekday.setdefault(day.weekday(), []).append(day.day)
            day += timedelta(days=1)
        weekdays = " · ".join(
            f"{DAYS[w]}: {', '.join(str(d) for d in by_weekday[w])}" for w in range(7)
        )
        lines.append(f"{MONTHS[month_start.month - 1].capitalize()} {month_start.year} — {weekdays}")
    return "\n".join(lines)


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

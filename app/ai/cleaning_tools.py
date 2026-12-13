"""Herramientas de los cuadrantes de limpieza (Hito 14).

Mismo patrón que tools.py: definiciones estrictas que se envían al modelo,
validación con Pydantic (nunca confiamos en lo que envía) y un registro de lo
que se puede ejecutar. execute_tool (tools.py) las despacha solo si el agente
tiene almacén de cuadrantes.

El modelo trabaja con NOMBRES, guarda directamente y nunca suma: los totales
los da get_month (calculados por SQL). Los importes salen como texto con dos
decimales ("130.00"): exactos, y json.dumps no acepta Decimal.

Ver docs/superpowers/specs/2026-12-10-herramientas-cuadrantes-design.md
"""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from app.domain.cleanings import CleaningInput, ExtraKind, ExtraWorkInput, MonthView, NoteInput, PayMode
from app.infrastructure.cleaning_store import PostgresCleaningStore

# --- Piezas de los esquemas JSON ---

_NAME = {"type": "string", "description": "Nombre tal como lo dice la usuaria"}
_MONTH = {"type": "string", "description": "Mes en formato AAAA-MM (si no lo dicen, el actual)"}
_PAY_MODE = {
    "type": ["string", "null"],
    "enum": ["hourly", "fixed", "monthly", None],
    "description": (
        "hourly = por horas, fixed = precio cerrado por limpieza, monthly = cuota mensual. "
        "null para usar la del edificio"
    ),
}


def _number_or_null(description: str) -> dict:
    return {"type": ["number", "null"], "description": description}


def _tool(name: str, description: str, properties: dict) -> dict:
    """Definición en modo estricto: todo en "required" y nada más que lo declarado."""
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


_ROW = {
    "type": "object",
    "properties": {
        "day": {"type": "string", "description": "Fecha AAAA-MM-DD"},
        "building": _NAME,
        "employee": _NAME,
        "pay_mode": _PAY_MODE,
        "hours": _number_or_null("Horas trabajadas (si es por horas), o null"),
        "hourly_rate": _number_or_null("€/hora si no es el del edificio, o null"),
        "amount": _number_or_null("€ por esta limpieza si es precio cerrado distinto al del edificio, o null"),
        "note": {"type": ["string", "null"], "description": "Observación de esta limpieza, o null"},
    },
    "required": ["day", "building", "employee", "pay_mode", "hours", "hourly_rate", "amount", "note"],
    "additionalProperties": False,
}

CLEANING_TOOL_DEFINITIONS: list[dict] = [
    _tool(
        "add_employee",
        "Da de alta una empleada nueva. Solo si la usuaria ha confirmado que es nueva.",
        {"name": _NAME},
    ),
    _tool(
        "add_building",
        "Da de alta un edificio nuevo con su forma de pago y precio por defecto. "
        "Solo si la usuaria ha confirmado que es nuevo.",
        {
            "name": {"type": "string", "description": "Normalmente la dirección"},
            "default_pay_mode": {
                "type": "string",
                "enum": ["hourly", "fixed", "monthly"],
                "description": "hourly = por horas, fixed = precio cerrado por limpieza, monthly = cuota mensual",
            },
            "default_price": _number_or_null("€/hora, €/limpieza o €/mes según la forma de pago, o null"),
            "schedule": {
                "type": ["string", "null"],
                "description": "Periodicidad en texto ('todos los jueves', '4 veces/mes'), o null",
            },
        },
    ),
    _tool(
        "add_cleanings",
        "Guarda una o varias limpiezas de UN mismo mes (una llamada por mes). "
        "Lo que no digas (forma de pago, precio) se toma del edificio. "
        "Para días de la semana, copia las fechas del calendario de tus instrucciones.",
        {"rows": {"type": "array", "items": _ROW, "description": "Una fila por empleada y limpieza"}},
    ),
    _tool(
        "set_monthly_fee",
        "Pone la cuota mensual de una empleada en un edificio (forma de pago mensual). "
        "Si ya había una ese mes, la sustituye.",
        {
            "month": _MONTH,
            "building": _NAME,
            "employee": _NAME,
            "amount": {"type": "number", "description": "€ al mes"},
        },
    ),
    _tool(
        "add_note",
        "Guarda una observación de una empleada en un mes. Con importe es un ajuste del "
        "total (positivo = plus, negativo = descuento).",
        {
            "month": _MONTH,
            "employee": _NAME,
            "text": {"type": "string", "description": "La observación"},
            "amount": _number_or_null("€ a sumar (o restar, en negativo), o null si es solo una observación"),
        },
    ),
    _tool(
        "get_month",
        "Limpiezas, cuotas, notas, horas extra y otros trabajos (con sus ids) y totales de cada empleada en un mes. "
        "Úsala para los totales (nunca sumes tú), para ver ids antes de borrar y para "
        "responder qué hay apuntado.",
        {"month": _MONTH},
    ),
    _tool(
        "delete_entry",
        "Borra una limpieza, cuota, nota o trabajo extra por su id (tómalo de get_month). "
        "Devuelve qué ha borrado: dilo en tu respuesta. Para corregir: borra y vuelve a añadir.",
        {
            "kind": {"type": "string", "enum": ["cleaning", "fee", "note", "extra"]},
            "id": {"type": "integer"},
        },
    ),
    _tool(
        "add_extra_work",
        "Guarda horas extra y otros trabajos de un mes (todos o ninguno): fecha, edificio o "
        "motivo e importe que dice la usuaria; las horas extra llevan también las horas.",
        {
            "month": _MONTH,
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "employee": _NAME,
                        "day": {"type": "string", "description": "Fecha AAAA-MM-DD (del mes indicado)"},
                        "kind": {
                            "type": "string",
                            "enum": ["overtime", "other"],
                            "description": "overtime = horas extra, other = otro trabajo",
                        },
                        "description": {"type": "string", "description": "Edificio o motivo"},
                        "hours": _number_or_null("Horas (solo en horas extra), o null en otro trabajo"),
                        "amount": {"type": "number", "description": "€ que dice la usuaria (no lo calcules)"},
                    },
                    "required": ["employee", "day", "kind", "description", "hours", "amount"],
                    "additionalProperties": False,
                },
            },
        },
    ),
]


# --- Validación (Pydantic) ---


def _parse_month(value: object) -> object:
    """"2027-01" → date(2027, 1, 1). Lo demás lo rechaza Pydantic."""
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}", value):
        return date(int(value[:4]), int(value[5:]), 1)
    raise ValueError("el mes debe tener el formato AAAA-MM")


Month = Annotated[date, BeforeValidator(_parse_month)]
Name = Annotated[str, Field(min_length=1, max_length=100)]


class _Args(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class AddEmployeeArgs(_Args):
    name: Name


class AddBuildingArgs(_Args):
    name: Name
    default_pay_mode: PayMode
    default_price: Decimal | None
    schedule: str | None = Field(default=None, max_length=100)


class RowArgs(_Args):
    day: date
    building: Name
    employee: Name
    pay_mode: PayMode | None
    hours: Decimal | None
    hourly_rate: Decimal | None
    amount: Decimal | None
    note: str | None = Field(default=None, max_length=500)


class AddCleaningsArgs(_Args):
    rows: list[RowArgs] = Field(min_length=1, max_length=200)


class SetMonthlyFeeArgs(_Args):
    month: Month
    building: Name
    employee: Name
    amount: Decimal


class AddNoteArgs(_Args):
    month: Month
    employee: Name
    text: str = Field(min_length=1, max_length=500)
    amount: Decimal | None


class GetMonthArgs(_Args):
    month: Month


class ExtraItemArgs(_Args):
    employee: Name
    day: date
    kind: ExtraKind
    description: str = Field(min_length=1, max_length=200)
    hours: Decimal | None
    amount: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def _hours_only_in_overtime(self):
        if self.kind == "overtime" and (self.hours is None or self.hours <= 0):
            raise ValueError("las horas extra necesitan las horas (mayores que 0)")
        if self.kind == "other" and self.hours is not None:
            raise ValueError("un otro trabajo no lleva horas (pon hours null)")
        return self


class AddExtraWorkArgs(_Args):
    month: Month
    items: list[ExtraItemArgs] = Field(min_length=1, max_length=30)


class DeleteEntryArgs(_Args):
    kind: Literal["cleaning", "fee", "note", "extra"]
    id: int


# --- Ejecución ---
# user_id lo pone el agente (el remitente), nunca el modelo. Los errores de
# datos (InvalidCleaningData) los convierte execute_tool en {"ok": False, ...}.


async def _add_employee(args: AddEmployeeArgs, user_id: str, store: PostgresCleaningStore) -> dict:
    employee = await store.add_employee(user_id, args.name)
    return {"ok": True, "employee": employee.name}


async def _add_building(args: AddBuildingArgs, user_id: str, store: PostgresCleaningStore) -> dict:
    building = await store.add_building(
        user_id, args.name, args.default_pay_mode, args.schedule, args.default_price
    )
    return {"ok": True, "building": building.name}


async def _add_cleanings(args: AddCleaningsArgs, user_id: str, store: PostgresCleaningStore) -> dict:
    month = args.rows[0].day.replace(day=1)
    if any(r.day.replace(day=1) != month for r in args.rows):
        return {
            "ok": False,
            "error": "Todas las limpiezas de una llamada deben ser del mismo mes: haz una llamada por mes.",
        }
    rows = [CleaningInput(**r.model_dump()) for r in args.rows]
    result = await store.save_month(user_id, month, rows)
    return {"ok": True, "saved": result.cleanings, "warnings": result.warnings}


async def _set_monthly_fee(args: SetMonthlyFeeArgs, user_id: str, store: PostgresCleaningStore) -> dict:
    fee, previous = await store.set_monthly_fee(
        user_id, args.month, args.building, args.employee, args.amount
    )
    return {"ok": True, "amount": _money(fee.amount), "previous": _money(previous)}


async def _add_note(args: AddNoteArgs, user_id: str, store: PostgresCleaningStore) -> dict:
    note = NoteInput(args.employee, args.text, args.amount)
    await store.save_month(user_id, args.month, [], notes=[note])
    return {"ok": True}


async def _get_month(args: GetMonthArgs, user_id: str, store: PostgresCleaningStore) -> dict:
    return {"ok": True, **_month_to_dict(await store.month_view(user_id, args.month))}


async def _add_extra_work(args: AddExtraWorkArgs, user_id: str, store: PostgresCleaningStore) -> dict:
    items = [ExtraWorkInput(**item.model_dump()) for item in args.items]
    return {"ok": True, "saved": await store.add_extra_work(user_id, args.month, items)}


_KIND_NAMES = {
    "cleaning": "ninguna limpieza", "fee": "ninguna cuota", "note": "ninguna nota", "extra": "ningún trabajo extra"
}


async def _delete_entry(args: DeleteEntryArgs, user_id: str, store: PostgresCleaningStore) -> dict:
    deleted = await store.delete_entry(user_id, args.kind, args.id)
    if deleted is None:
        return {"ok": False, "error": f"No existe {_KIND_NAMES[args.kind]} con id {args.id}"}
    # Qué se ha borrado: el modelo lo dice en la respuesta (si no era eso, se nota).
    return {"ok": True, "deleted": deleted}


CLEANING_REGISTRY = {
    "add_employee": (AddEmployeeArgs, _add_employee),
    "add_building": (AddBuildingArgs, _add_building),
    "add_cleanings": (AddCleaningsArgs, _add_cleanings),
    "set_monthly_fee": (SetMonthlyFeeArgs, _set_monthly_fee),
    "add_note": (AddNoteArgs, _add_note),
    "get_month": (GetMonthArgs, _get_month),
    "delete_entry": (DeleteEntryArgs, _delete_entry),
    "add_extra_work": (AddExtraWorkArgs, _add_extra_work),
}


# --- Lo que ve el modelo ---


def _money(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


def _month_to_dict(view: MonthView) -> dict:
    return {
        "month": view.month.strftime("%Y-%m"),
        "cleanings": [
            {
                "id": c.id,
                "day": c.day.isoformat(),
                "building": c.building,
                "employee": c.employee,
                "pay_mode": c.pay_mode,
                "hours": _money(c.hours),
                "hourly_rate": _money(c.hourly_rate),
                "amount": _money(c.amount),
                "note": c.note,
            }
            for c in view.cleanings
        ],
        "fees": [
            {"id": f.id, "building": f.building, "employee": f.employee, "amount": _money(f.amount)}
            for f in view.fees
        ],
        "notes": [
            {"id": n.id, "employee": n.employee, "text": n.text, "amount": _money(n.amount)}
            for n in view.notes
        ],
        "extras": [
            {
                "id": e.id,
                "employee": e.employee,
                "day": e.day.isoformat(),
                "kind": e.kind,
                "description": e.description,
                "hours": _money(e.hours),
                "amount": _money(e.amount),
            }
            for e in view.extras
        ],
        "totals": [
            {
                "employee": t.name,
                "hourly": _money(t.hourly),
                "fixed": _money(t.fixed),
                "fees": _money(t.fees),
                "adjustments": _money(t.adjustments),
                "extras": _money(t.extras),
                "total": _money(t.total),
            }
            for t in view.totals
        ],
    }

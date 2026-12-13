"""Cuadrantes de limpieza (Hito 13): empleadas, edificios, limpiezas, cuotas y notas.

Entidades del dominio: no saben nada de bases de datos. Importes y horas en
Decimal, nunca float (0.1 + 0.2 != 0.3 en float).

Ver docs/superpowers/specs/2026-12-10-base-de-datos-cuadrantes-design.md
"""

import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

# hourly = por horas · fixed = precio cerrado por limpieza · monthly = cuota mensual
PayMode = Literal["hourly", "fixed", "monthly"]
# Lo que se puede borrar por id (Hito 14).
EntryKind = Literal["cleaning", "fee", "note", "extra"]
# Horas extra y otros trabajos: fecha, motivo e importe (lo dice la usuaria).
ExtraKind = Literal["other", "overtime"]


def name_key(name: str) -> str:
    """Clave para comparar nombres: sin mayúsculas, espacios de los extremos ni tildes.

    "Maria" y "María" son la misma persona (si no, una falta de tilde crearía una
    segunda empleada y partiría sus cuentas). Se compara SIEMPRE en Python, nunca
    con lower() de Postgres: los dos pasan algunas letras a minúsculas distinto ("İ").
    """
    decomposed = unicodedata.normalize("NFKD", name.strip().lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


class InvalidCleaningData(ValueError):
    """Datos que no se pueden guardar. El mensaje (en español) es para el modelo."""


@dataclass
class Employee:
    id: int
    name: str


@dataclass
class Building:
    id: int
    name: str  # normalmente la dirección
    default_pay_mode: PayMode
    schedule: str | None = None  # periodicidad, solo informativa
    default_price: Decimal | None = None  # €/h, €/limpieza o €/mes según default_pay_mode


@dataclass
class Cleaning:
    """UNA empleada en UNA limpieza."""

    id: int
    day: date
    building_id: int
    employee_id: int
    pay_mode: PayMode
    hours: Decimal | None = None
    hourly_rate: Decimal | None = None
    amount: Decimal | None = None
    note: str | None = None


@dataclass
class MonthlyFee:
    id: int
    month: date  # siempre el día 1
    building_id: int
    employee_id: int
    amount: Decimal


@dataclass
class EmployeeNote:
    """Observación; con importe es un ajuste (+ o −) del total del mes."""

    id: int
    employee_id: int
    month: date  # siempre el día 1
    text: str
    amount: Decimal | None = None


# --- Entradas: lo que escribe el modelo, con NOMBRES (no ids) ---
# Lo que la fila no diga (forma de pago, precio) sale del edificio.


@dataclass
class CleaningInput:
    day: date
    building: str
    employee: str
    pay_mode: PayMode | None = None
    hours: Decimal | None = None
    hourly_rate: Decimal | None = None
    amount: Decimal | None = None
    note: str | None = None


@dataclass
class FeeInput:
    building: str
    employee: str
    amount: Decimal


@dataclass
class NoteInput:
    employee: str
    text: str
    amount: Decimal | None = None


@dataclass
class ExtraWorkInput:
    """Otro trabajo u hora extra. Las horas solo en las horas extra; el importe no se calcula."""

    employee: str
    day: date
    kind: ExtraKind
    description: str  # edificio o motivo, texto libre
    hours: Decimal | None
    amount: Decimal


@dataclass
class SaveResult:
    cleanings: int
    fees: int
    notes: int
    warnings: list[str]  # avisos para el modelo (no impiden guardar)


@dataclass
class EmployeeTotal:
    employee_id: int
    name: str
    hourly: Decimal
    fixed: Decimal
    fees: Decimal
    adjustments: Decimal
    extras: Decimal  # horas extra y otros trabajos
    total: Decimal


# --- Vista de un mes (Hito 14): con nombres en vez de ids de empleada/edificio ---


@dataclass
class CleaningView:
    id: int
    day: date
    building: str
    employee: str
    pay_mode: PayMode
    hours: Decimal | None
    hourly_rate: Decimal | None
    amount: Decimal | None
    note: str | None


@dataclass
class FeeView:
    id: int
    building: str
    employee: str
    amount: Decimal


@dataclass
class NoteView:
    id: int
    employee: str
    text: str
    amount: Decimal | None


@dataclass
class ExtraWorkView:
    id: int
    employee: str
    day: date
    kind: ExtraKind
    description: str
    hours: Decimal | None
    amount: Decimal


@dataclass
class MonthView:
    month: date
    cleanings: list[CleaningView]
    fees: list[FeeView]
    notes: list[NoteView]
    totals: list[EmployeeTotal]
    extras: list[ExtraWorkView]  # por fecha

"""PDF del cuadrante de una empleada (Hito 16): los datos que rellenan la plantilla.

Todo ya formateado como texto ("1.234,50"): la plantilla solo los coloca.
Ver docs/superpowers/specs/2026-12-12-pdf-cuadrantes-design.md
"""

from dataclasses import dataclass

DAY_NAMES = ["LUNES", "MARTES", "MIÉRCOLES", "JUEVES", "VIERNES", "SÁBADO", "DOMINGO"]
MONTH_NAMES = [
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE",
]
REPEATED = "*"  # importe ya contado en otro día de la semana


class TemplateInvalid(ValueError):
    """La plantilla no sirve (no compila, le falta algo o no cabe). Mensaje para el modelo."""


@dataclass(frozen=True)
class PlanRow:
    building: str
    task: str
    per_week: int  # V/SEM.: días distintos de la semana en que lo limpia
    amount: str  # "160,00" o "*"


@dataclass(frozen=True)
class PlanDay:
    name: str  # "LUNES"
    rows: list[PlanRow]


@dataclass(frozen=True)
class OtherJob:
    date: str
    description: str
    amount: str


@dataclass(frozen=True)
class OvertimeRow:
    date: str  # "12/01"
    description: str  # edificio o motivo
    hours: str  # "2,5 h"
    amount: str


@dataclass(frozen=True)
class CuadranteData:
    month_name: str  # "ENERO"
    year: int
    employee: str
    days: list[PlanDay]
    cleanings_amount: str  # importe mensual de limpiezas (por horas + precio cerrado + cuotas)
    others: list[OtherJob]
    overtime: list[OvertimeRow]
    total: str
    has_repeated: bool  # hay algún "*": la plantilla muestra la nota al pie

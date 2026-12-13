"""Del mes guardado en Postgres a los datos del cuadrante PDF de una empleada (Hito 16).

Código puro: los importes salen de aquí (Decimal), nunca del modelo.
"""

from decimal import ROUND_HALF_UP, Decimal

from app.domain.cleanings import CleaningView, InvalidCleaningData, MonthView, name_key
from app.domain.cuadrante import (
    DAY_NAMES,
    MONTH_NAMES,
    REPEATED,
    CuadranteData,
    OtherJob,
    OvertimeRow,
    PlanDay,
    PlanRow,
)

CENT = Decimal("0.01")


def format_eur(value: Decimal) -> str:
    """1234.5 → "1.234,50" (formato español, sin símbolo)."""
    text = f"{value.quantize(CENT, rounding=ROUND_HALF_UP):,.2f}"  # "1,234.50"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def format_hours(value: Decimal) -> str:
    """2.50 → "2,5 h"; 3.00 → "3 h" (sin ceros sobrantes)."""
    text = f"{value.normalize():f}".replace(".", ",")
    return f"{text} h"


def _value(cleaning: CleaningView) -> Decimal:
    """Lo que vale una limpieza, igual que monthly_totals (las de cuota valen su cuota aparte)."""
    if cleaning.pay_mode == "hourly" and cleaning.hours is not None and cleaning.hourly_rate is not None:
        return (cleaning.hours * cleaning.hourly_rate).quantize(CENT, rounding=ROUND_HALF_UP)
    if cleaning.pay_mode == "fixed" and cleaning.amount is not None:
        return cleaning.amount
    return Decimal("0")


def build_cuadrante(view: MonthView, employee: str) -> CuadranteData:
    month_text = f"{MONTH_NAMES[view.month.month - 1].lower()} {view.month.year}"
    wanted = name_key(employee)  # como el almacén: "maria" encuentra a "María"
    totals = next((t for t in view.totals if name_key(t.name) == wanted), None)
    cleanings = [c for c in view.cleanings if name_key(c.employee) == wanted]
    fees = [f for f in view.fees if name_key(f.employee) == wanted]
    notes = [n for n in view.notes if name_key(n.employee) == wanted]
    extras = sorted((e for e in view.extras if name_key(e.employee) == wanted), key=lambda e: e.day)
    if totals is None or not (cleanings or fees or notes or extras):
        raise InvalidCleaningData(f"No hay nada de {employee.strip()} en {month_text}")

    fee_by_building = {f.building: f.amount for f in fees}
    amount_by_building: dict[str, Decimal] = {}
    weekdays_by_building: dict[str, set[int]] = {}
    # día de la semana → edificio → notas (dict: conserva el orden de primera aparición)
    plan: dict[int, dict[str, list[str]]] = {}
    for c in cleanings:  # month_view ya las da por fecha
        amount_by_building[c.building] = amount_by_building.get(c.building, Decimal("0")) + _value(c)
        weekday = c.day.weekday()
        weekdays_by_building.setdefault(c.building, set()).add(weekday)
        tasks = plan.setdefault(weekday, {}).setdefault(c.building, [])
        if c.note and c.note not in tasks:
            tasks.append(c.note)

    shown: set[str] = set()  # edificios cuyo importe ya salió (lunes → domingo)
    days = []
    for weekday, name in enumerate(DAY_NAMES):
        if weekday >= 5 and weekday not in plan:
            continue  # sábado y domingo solo si hay limpiezas
        rows = []
        for building, tasks in plan.get(weekday, {}).items():
            if building in shown:
                amount = REPEATED
            else:
                shown.add(building)
                # cuota (si la hay) + limpiezas por horas o precio cerrado del mismo edificio
                amount = format_eur(fee_by_building.get(building, Decimal("0")) + amount_by_building[building])
            rows.append(PlanRow(building, "; ".join(tasks), len(weekdays_by_building[building]), amount))
        days.append(PlanDay(name, rows))

    # Otros trabajos: primero los que tienen fecha; luego los ajustes del mes (sin fecha).
    others = [
        OtherJob(f"{e.day:%d/%m}", e.description, format_eur(e.amount)) for e in extras if e.kind == "other"
    ]
    others += [OtherJob("", n.text, format_eur(n.amount)) for n in notes if n.amount is not None]
    overtime = [
        OvertimeRow(f"{e.day:%d/%m}", e.description, format_hours(e.hours), format_eur(e.amount))
        for e in extras
        if e.kind == "overtime"
    ]
    return CuadranteData(
        month_name=MONTH_NAMES[view.month.month - 1],
        year=view.month.year,
        employee=totals.name,
        days=days,
        cleanings_amount=format_eur(totals.hourly + totals.fixed + totals.fees),
        others=others,
        overtime=overtime,
        total=format_eur(totals.total),
        has_repeated=any(r.amount == REPEATED for d in days for r in d.rows),
    )


def sample_cuadrante() -> CuadranteData:
    """Un cuadrante lleno (6 edificios por día, 3 otros trabajos, 2 horas extra) para validar la plantilla."""
    days = [
        PlanDay(name, [
            PlanRow(
                f"Edificio de ejemplo {d * 6 + i + 1}, portal y escaleras",
                "escaleras y portal",
                2,
                REPEATED if i == 5 else "1.234,56",
            )
            for i in range(6)
        ])
        for d, name in enumerate(DAY_NAMES[:5])
    ]
    others = [OtherJob(f"{i + 10}/01", f"Trabajo puntual de ejemplo {i + 1}", "45,00") for i in range(3)]
    overtime = [
        OvertimeRow("15/09", "Hora extra de ejemplo 1", "3,5 h", "42,00"),
        OvertimeRow("22/09", "Hora extra de ejemplo 2", "1 h", "12,00"),
    ]
    return CuadranteData(
        month_name="SEPTIEMBRE",
        year=2027,
        employee="Empleada de Ejemplo",
        days=days,
        cleanings_amount="9.876,54",
        others=others,
        overtime=overtime,
        total="10.011,54",
        has_repeated=True,
    )

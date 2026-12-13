"""Hito 16: datos del cuadrante de una empleada (sin base de datos)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.application.cuadrante_data import build_cuadrante, format_eur, format_hours, sample_cuadrante
from app.domain.cleanings import (
    CleaningView,
    EmployeeTotal,
    ExtraWorkView,
    FeeView,
    InvalidCleaningData,
    MonthView,
    NoteView,
)
from app.domain.cuadrante import OtherJob, OvertimeRow, PlanRow

JAN = date(2027, 1, 1)  # 1 de enero de 2027 es viernes


def days_of(weekday: int) -> list[date]:
    """Todas las fechas de enero 2027 que caen en ese día de la semana (0 = lunes)."""
    return [JAN + timedelta(d) for d in range(31) if (JAN + timedelta(d)).weekday() == weekday]


def hourly(day: date, building: str, employee: str = "Ana", note: str | None = None) -> CleaningView:
    return CleaningView(0, day, building, employee, "hourly", Decimal("2"), Decimal("12"), None, note)


def monthly(day: date, building: str, employee: str = "Ana") -> CleaningView:
    return CleaningView(0, day, building, employee, "monthly", None, None, None, None)


def total(name: str, hourly=0, fixed=0, fees=0, adjustments=0, extras=0) -> EmployeeTotal:
    h, f, c, a, e = (Decimal(str(v)) for v in (hourly, fixed, fees, adjustments, extras))
    return EmployeeTotal(1, name, h, f, c, a, e, h + f + c + a + e)


def view(cleanings=(), fees=(), notes=(), totals=None, extras=()) -> MonthView:
    return MonthView(JAN, list(cleanings), list(fees), list(notes), totals or [total("Ana", 192)], list(extras))


def day(data, name):
    return next(d for d in data.days if d.name == name)


def test_format_eur():
    assert format_eur(Decimal("1234.5")) == "1.234,50"
    assert format_eur(Decimal("0")) == "0,00"
    assert format_eur(Decimal("1234567.891")) == "1.234.567,89"


def test_building_on_tuesday_and_thursday():
    cleanings = [hourly(d, "Calle Sol 4") for d in days_of(1) + days_of(3)]  # 4 martes + 4 jueves
    data = build_cuadrante(view(cleanings), "Ana")

    assert day(data, "MARTES").rows == [PlanRow("Calle Sol 4", "", 2, "192,00")]
    assert day(data, "JUEVES").rows == [PlanRow("Calle Sol 4", "", 2, "*")]
    assert data.has_repeated is True


def test_monthly_fee_building_shows_the_fee():
    cleanings = [monthly(d, "Martín Belda 32") for d in days_of(0)]
    fees = [FeeView(1, "Martín Belda 32", "Ana", Decimal("130"))]
    data = build_cuadrante(view(cleanings, fees, totals=[total("Ana", fees=130)]), "Ana")

    assert day(data, "LUNES").rows == [PlanRow("Martín Belda 32", "", 1, "130,00")]
    assert data.has_repeated is False


def test_fee_without_dated_cleanings_counts_in_totals_only():
    fees = [FeeView(1, "Martín Belda 32", "Ana", Decimal("130"))]
    data = build_cuadrante(view(fees=fees, totals=[total("Ana", fees=130)]), "Ana")

    assert all(d.rows == [] for d in data.days)
    assert data.cleanings_amount == "130,00"
    assert data.total == "130,00"


def test_amounts_come_from_totals():
    t = total("Ana", hourly=100, fixed=50, fees=130, adjustments=25)
    data = build_cuadrante(view([hourly(JAN, "Calle Sol 4")], totals=[t]), "Ana")

    assert data.cleanings_amount == "280,00"
    assert data.total == "305,00"


def test_notes_with_amount_are_other_jobs_and_notes_without_are_not():
    notes = [
        NoteView(1, "Ana", "Cristales portal", Decimal("25")),
        NoteView(2, "Ana", "Vacaciones del 10 al 15", None),
        NoteView(3, "Luis", "No es de Ana", Decimal("9")),
    ]
    data = build_cuadrante(view(notes=notes), "Ana")

    assert data.others == [OtherJob("", "Cristales portal", "25,00")]


def test_cleaning_notes_become_the_task():
    mondays = days_of(0)
    cleanings = [
        hourly(mondays[0], "Calle Sol 4", note="escaleras"),
        hourly(mondays[1], "Calle Sol 4", note="portal"),
        hourly(mondays[2], "Calle Sol 4", note="escaleras"),
    ]
    data = build_cuadrante(view(cleanings), "Ana")

    assert day(data, "LUNES").rows[0].task == "escaleras; portal"


def test_weekdays_always_present_weekend_only_if_used():
    data = build_cuadrante(view([hourly(days_of(0)[0], "Calle Sol 4")]), "Ana")
    assert [d.name for d in data.days] == ["LUNES", "MARTES", "MIÉRCOLES", "JUEVES", "VIERNES"]

    data = build_cuadrante(view([hourly(days_of(5)[0], "Calle Sol 4")]), "Ana")
    assert [d.name for d in data.days][-1] == "SÁBADO"
    assert day(data, "SÁBADO").rows[0].building == "Calle Sol 4"


def test_only_this_employee_and_rows_in_order_of_first_appearance():
    mondays = days_of(0)
    cleanings = [
        hourly(mondays[1], "Segundo"),
        hourly(mondays[0], "Primero"),
        hourly(mondays[0], "De Luis", employee="Luis"),
    ]
    data = build_cuadrante(view(sorted(cleanings, key=lambda c: c.day)), "Ana")

    assert [r.building for r in day(data, "LUNES").rows] == ["Primero", "Segundo"]


def test_employee_name_is_case_insensitive_and_unknown_raises():
    data = build_cuadrante(view([hourly(JAN, "Calle Sol 4")]), "ana")
    assert data.employee == "Ana"

    with pytest.raises(InvalidCleaningData, match="No hay nada de Pepa en enero 2027"):
        build_cuadrante(view(), "Pepa")


def test_employee_without_anything_this_month_raises():
    # Está en totals (con 0), pero no tiene limpiezas, cuotas ni notas: no hay PDF vacío.
    with pytest.raises(InvalidCleaningData, match="No hay nada de Ana en enero 2027"):
        build_cuadrante(view(totals=[total("Ana")]), "Ana")


def test_month_name_and_year():
    data = build_cuadrante(view([hourly(JAN, "Calle Sol 4")]), "Ana")
    assert (data.month_name, data.year) == ("ENERO", 2027)


def test_sample_is_full():
    sample = sample_cuadrante()
    assert all(len(d.rows) == 6 for d in sample.days[:5])
    assert len(sample.others) == 3
    assert sample.has_repeated is True


# --- Revisión del Hito 16 ---


def test_name_without_accent_finds_the_employee():
    # El almacén trata "Maria" y "María" como la misma persona; el cuadrante también.
    cleanings = [hourly(JAN, "Calle Sol 4", employee="María")]
    data = build_cuadrante(view(cleanings, totals=[total("María", 24)]), "maria")
    assert data.employee == "María"
    assert day(data, "VIERNES").rows[0].building == "Calle Sol 4"


def test_fee_building_with_extra_cleanings_shows_both():
    # Cuota de 100 € y además 2 h a 12 € en el mismo edificio: la fila suma 124.
    cleanings = [monthly(days_of(0)[0], "Martín Belda 32"), hourly(days_of(0)[1], "Martín Belda 32")]
    fees = [FeeView(1, "Martín Belda 32", "Ana", Decimal("100"))]
    data = build_cuadrante(view(cleanings, fees, totals=[total("Ana", hourly=24, fees=100)]), "Ana")
    assert day(data, "LUNES").rows[0].amount == "124,00"


# --- Horas extra y otros trabajos ---


def extra_work(day: int, kind: str, description: str, hours, amount, employee="Ana") -> ExtraWorkView:
    return ExtraWorkView(
        0, employee, date(2027, 1, day), kind, description,
        None if hours is None else Decimal(str(hours)), Decimal(str(amount)),
    )


def test_others_have_dated_jobs_first_then_adjustments():
    extras = [extra_work(20, "other", "Cristales del portal", None, 45), extra_work(5, "other", "Garaje", None, 20)]
    notes = [NoteView(1, "Ana", "Plus de Navidad", Decimal("50"))]

    data = build_cuadrante(view(notes=notes, extras=extras), "Ana")

    assert data.others == [
        OtherJob("05/01", "Garaje", "20,00"),
        OtherJob("20/01", "Cristales del portal", "45,00"),
        OtherJob("", "Plus de Navidad", "50,00"),
    ]


def test_overtime_rows_show_date_reason_hours_and_amount():
    extras = [
        extra_work(12, "overtime", "Martín Belda 32", 2.5, 30),
        extra_work(14, "overtime", "Otra", 1, 12, employee="Luis"),  # de otra empleada
    ]

    data = build_cuadrante(view(extras=extras), "Ana")

    assert data.overtime == [OvertimeRow("12/01", "Martín Belda 32", "2,5 h", "30,00")]
    assert data.others == []


def test_hours_format():
    assert format_hours(Decimal("2.50")) == "2,5 h"
    assert format_hours(Decimal("3.00")) == "3 h"
    assert format_hours(Decimal("0.75")) == "0,75 h"


def test_only_extra_work_is_enough_for_a_cuadrante():
    data = build_cuadrante(view(extras=[extra_work(12, "overtime", "Martín Belda 32", 2, 24)],
                                totals=[total("Ana", extras=24)]), "Ana")

    assert data.total == "24,00" and data.days  # días laborables vacíos, pero hay cuadrante


def test_sample_has_overtime():
    assert len(sample_cuadrante().overtime) == 2

"""Cuadrantes (Hito 13): el total de cada empleada en un mes (lo calcula SQL, nunca el modelo)."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.domain.cleanings import CleaningInput, FeeInput, InvalidCleaningData, NoteInput
from app.infrastructure.cleaning_store import PostgresCleaningStore
from app.infrastructure.db import make_engine, make_session_factory

pytestmark = pytest.mark.anyio

ANA = "34600000001"
LUIS = "34600000002"
JAN = date(2027, 1, 1)
FEB = date(2027, 2, 1)
TABLES = "employees, buildings, cleanings, monthly_fees, employee_notes"
ZERO = Decimal("0")


@pytest.fixture
async def store(pg_url):
    engine = make_engine(pg_url)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    store = PostgresCleaningStore(make_session_factory(engine))
    await store.add_employee(ANA, "Lucía")
    await store.add_employee(ANA, "Ana")
    await store.add_building(ANA, "Martín Belda 32", "monthly", "4 veces/mes", Decimal("130"))
    await store.add_building(ANA, "Calle Sol 4", "hourly", "3 veces/mes", Decimal("12"))
    await store.add_building(ANA, "Calle Luz 9", "fixed", None, Decimal("30"))
    yield store
    await engine.dispose()


def _fixed(day: date, amount: str, employee: str = "Ana") -> CleaningInput:
    return CleaningInput(day, "Calle Luz 9", employee, amount=Decimal(amount))


async def _totals_by_name(store, user_id=ANA, month=JAN):
    return {t.name: t for t in await store.monthly_totals(user_id, month)}


async def test_january_example_from_spec(store):
    await store.save_month(
        ANA,
        JAN,
        [
            *[CleaningInput(date(2027, 1, d), "Martín Belda 32", "Lucía") for d in (7, 14, 21, 28)],
            CleaningInput(date(2027, 1, 8), "Calle Sol 4", "Ana", hours=Decimal("3")),
            CleaningInput(date(2027, 1, 15), "Calle Sol 4", "Ana", hours=Decimal("3")),
            CleaningInput(date(2027, 1, 22), "Calle Sol 4", "Ana", hours=Decimal("2.5")),
        ],
        fees=[FeeInput("Martín Belda 32", "Lucía", Decimal("130"))],
        notes=[
            NoteInput("Ana", "Cristales extra", Decimal("20")),
            NoteInput("Lucía", "Faltó el 14, sin descuento"),
        ],
    )

    totals = await store.monthly_totals(ANA, JAN)

    assert [t.name for t in totals] == ["Ana", "Lucía"]
    ana, lucia = totals
    assert (ana.hourly, ana.adjustments, ana.total) == (
        Decimal("102.00"), Decimal("20.00"), Decimal("122.00"),
    )
    assert (lucia.fees, lucia.total) == (Decimal("130.00"), Decimal("130.00"))


async def test_fixed_cleanings_are_summed(store):
    await store.save_month(ANA, JAN, [_fixed(date(2027, 1, 7), "30"), _fixed(date(2027, 1, 8), "30")])

    assert (await _totals_by_name(store))["Ana"].fixed == Decimal("60.00")


async def test_negative_adjustment_reduces_total(store):
    await store.save_month(
        ANA,
        JAN,
        [],
        fees=[FeeInput("Martín Belda 32", "Lucía", Decimal("130"))],
        notes=[NoteInput("Lucía", "Faltó un día", Decimal("-40"))],
    )

    assert (await _totals_by_name(store))["Lucía"].total == Decimal("90.00")


async def test_month_boundaries(store):
    await store.save_month(ANA, JAN, [_fixed(date(2027, 1, 31), "30")])
    await store.save_month(ANA, FEB, [_fixed(date(2027, 2, 1), "50")])

    assert (await _totals_by_name(store, month=JAN))["Ana"].total == Decimal("30.00")
    assert (await _totals_by_name(store, month=FEB))["Ana"].total == Decimal("50.00")


async def test_employee_without_activity_has_zero_total(store):
    lucia = (await _totals_by_name(store))["Lucía"]

    assert (lucia.hourly, lucia.fixed, lucia.fees, lucia.adjustments, lucia.total) == (
        ZERO, ZERO, ZERO, ZERO, ZERO,
    )


async def test_hourly_amount_is_rounded_per_cleaning(store):
    await store.save_month(
        ANA,
        JAN,
        [CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Ana", hours=Decimal("2.5"), hourly_rate=Decimal("12.35"))],
    )

    assert (await _totals_by_name(store))["Ana"].hourly == Decimal("30.88")


async def test_totals_ignore_other_users(store):
    await store.add_employee(LUIS, "Pepa")
    await store.add_building(LUIS, "Calle Mar 1", "fixed", None, Decimal("30"))
    await store.save_month(LUIS, JAN, [CleaningInput(date(2027, 1, 7), "Calle Mar 1", "Pepa")])

    totals = await store.monthly_totals(ANA, JAN)

    assert [t.name for t in totals] == ["Ana", "Lucía"]
    assert all(t.total == ZERO for t in totals)


async def test_month_not_first_day_raises(store):
    with pytest.raises(InvalidCleaningData):
        await store.monthly_totals(ANA, date(2027, 1, 15))

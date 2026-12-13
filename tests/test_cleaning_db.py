"""Cuadrantes (Hito 13): las tablas y las reglas que hace cumplir PostgreSQL.

Se inserta con SQL directo, a propósito: estas reglas protegen los datos
aunque el código de Python (o el modelo) se equivoque.
"""

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.infrastructure.db import make_engine

pytestmark = pytest.mark.anyio

ANA = "34600000001"
TABLES = "employees, buildings, cleanings, monthly_fees, employee_notes"


@pytest.fixture
async def engine(pg_url):
    engine = make_engine(pg_url)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
        # Datos base: una empleada (id 1) y un edificio (id 1).
        await conn.execute(text(f"INSERT INTO employees (user_id, name) VALUES ('{ANA}', 'Lucía')"))
        await conn.execute(
            text(
                "INSERT INTO buildings (user_id, name, default_pay_mode, default_price) "
                f"VALUES ('{ANA}', 'Martín Belda 32', 'monthly', 130)"
            )
        )
    yield engine
    await engine.dispose()


async def _insert_cleaning(engine, pay_mode, hours="NULL", rate="NULL", amount="NULL"):
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO cleanings (user_id, day, building_id, employee_id, pay_mode, "
                "hours, hourly_rate, amount) "
                f"VALUES ('{ANA}', '2027-01-07', 1, 1, '{pay_mode}', {hours}, {rate}, {amount})"
            )
        )


async def test_migration_creates_cleaning_tables(engine):
    async with engine.connect() as conn:
        columns = await conn.run_sync(
            lambda c: {
                table: {col["name"] for col in inspect(c).get_columns(table)}
                for table in TABLES.split(", ")
            }
        )

    assert columns == {
        "employees": {"id", "user_id", "name"},
        "buildings": {"id", "user_id", "name", "schedule", "default_pay_mode", "default_price"},
        "cleanings": {
            "id", "user_id", "day", "building_id", "employee_id", "pay_mode",
            "hours", "hourly_rate", "amount", "note",
        },
        "monthly_fees": {"id", "user_id", "month", "building_id", "employee_id", "amount"},
        "employee_notes": {"id", "user_id", "employee_id", "month", "text", "amount"},
    }


async def test_hourly_cleaning_requires_hours_and_rate(engine):
    with pytest.raises(IntegrityError, match="ck_cleanings_pay_fields"):
        await _insert_cleaning(engine, "hourly", rate="12")


async def test_fixed_cleaning_rejects_hours(engine):
    with pytest.raises(IntegrityError, match="ck_cleanings_pay_fields"):
        await _insert_cleaning(engine, "fixed", hours="2", amount="30")


async def test_monthly_cleaning_has_no_money(engine):
    with pytest.raises(IntegrityError, match="ck_cleanings_pay_fields"):
        await _insert_cleaning(engine, "monthly", amount="130")

    await _insert_cleaning(engine, "monthly")  # sin dinero: se acepta


async def test_month_must_be_first_day(engine):
    with pytest.raises(IntegrityError, match="ck_monthly_fees_first_day"):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO monthly_fees (user_id, month, building_id, employee_id, amount) "
                    f"VALUES ('{ANA}', '2027-01-15', 1, 1, 130)"
                )
            )


async def test_cannot_delete_employee_with_cleanings(engine):
    await _insert_cleaning(engine, "monthly")

    with pytest.raises(IntegrityError):
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM employees"))


async def test_building_price_check_exists(engine):
    with pytest.raises(IntegrityError, match="ck_buildings_default_price"):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO buildings (user_id, name, default_pay_mode, default_price) "
                    f"VALUES ('{ANA}', 'Calle Luna 3', 'fixed', -1)"
                )
            )


# --- Horas extra y otros trabajos ---


@pytest.mark.parametrize(
    ("kind", "hours", "amount"),
    [("overtime", "NULL", 30), ("overtime", 0, 30), ("other", 2, 45), ("other", "NULL", -1), ("bonus", "NULL", 5)],
)
async def test_db_rejects_bad_extra_work(engine, kind, hours, amount):
    with pytest.raises(IntegrityError):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO extra_work (user_id, employee_id, day, kind, description, hours, amount) "
                    f"VALUES ('{ANA}', 1, '2027-01-12', '{kind}', 'x', {hours}, {amount})"
                )
            )


async def test_db_accepts_good_extra_work(engine):
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO extra_work (user_id, employee_id, day, kind, description, hours, amount) VALUES "
                f"('{ANA}', 1, '2027-01-12', 'overtime', 'Martín Belda 32', 2.5, 30), "
                f"('{ANA}', 1, '2027-01-20', 'other', 'Cristales', NULL, 45)"
            )
        )

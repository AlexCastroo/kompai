"""Herramientas de los cuadrantes (Hito 14): lo que el modelo puede pedir y lo que recibe."""

import json
import logging
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.ai.cleaning_tools import CLEANING_TOOL_DEFINITIONS
from app.ai.tools import execute_tool
from app.infrastructure.cleaning_store import PostgresCleaningStore
from app.infrastructure.db import make_engine, make_session_factory
from app.infrastructure.task_store import InMemoryTaskStore

pytestmark = pytest.mark.anyio

ANA = "34600000001"
TABLES = "employees, buildings, cleanings, monthly_fees, employee_notes"
THURSDAYS_JAN = ["2027-01-07", "2027-01-14", "2027-01-21", "2027-01-28"]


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
    yield store
    await engine.dispose()


async def call(store, name: str, args: dict) -> dict:
    """Como el agente: el modelo envía los argumentos como texto JSON."""
    return await execute_tool(name, json.dumps(args), ANA, InMemoryTaskStore(), cleanings=store)


def row(day: str, building: str, employee: str, **extra) -> dict:
    """Una fila de add_cleanings con todos los campos (el modo estricto los exige)."""
    base = {"pay_mode": None, "hours": None, "hourly_rate": None, "amount": None, "note": None}
    return {"day": day, "building": building, "employee": employee, **base, **extra}


async def january_example(store) -> None:
    rows = [row(d, "Martín Belda 32", "Lucía") for d in THURSDAYS_JAN]
    rows += [
        row("2027-01-08", "Calle Sol 4", "Ana", hours=3),
        row("2027-01-15", "Calle Sol 4", "Ana", hours=3),
        row("2027-01-22", "Calle Sol 4", "Ana", hours=2.5),
    ]
    assert (await call(store, "add_cleanings", {"rows": rows}))["ok"] is True
    await call(store, "set_monthly_fee", {"month": "2027-01", "building": "Martín Belda 32", "employee": "Lucía", "amount": 130})
    await call(store, "add_note", {"month": "2027-01", "employee": "Ana", "text": "Cristales extra", "amount": 20})


async def test_cleaning_tool_definitions_are_strict():
    names = {tool["name"] for tool in CLEANING_TOOL_DEFINITIONS}

    assert names == {
        "add_employee", "add_building", "add_cleanings", "set_monthly_fee",
        "add_note", "get_month", "delete_entry", "add_extra_work",
    }
    for tool in CLEANING_TOOL_DEFINITIONS:
        params = tool["parameters"]
        assert tool["strict"] is True
        assert params["required"] == list(params["properties"])
        assert params["additionalProperties"] is False


async def test_add_employee_and_building_tools(store):
    employee = await call(store, "add_employee", {"name": "María"})
    building = await call(store, "add_building", {
        "name": "Calle Juanito", "default_pay_mode": "monthly",
        "default_price": 130, "schedule": "todos los jueves",
    })

    assert employee == {"ok": True, "employee": "María"}
    assert building == {"ok": True, "building": "Calle Juanito"}


async def test_add_cleanings_saves_and_returns_warnings(store):
    rows = [row(d, "Martín Belda 32", "Lucía") for d in THURSDAYS_JAN]

    result = await call(store, "add_cleanings", {"rows": rows})

    assert result["ok"] is True
    assert result["saved"] == 4
    assert result["warnings"] == ["Lucía tiene limpiezas mensuales en «Martín Belda 32» sin cuota."]


async def test_add_cleanings_rejects_mixed_months(store):
    rows = [row("2027-01-31", "Calle Sol 4", "Ana", hours=2), row("2027-02-03", "Calle Sol 4", "Ana", hours=2)]

    result = await call(store, "add_cleanings", {"rows": rows})

    assert result["ok"] is False
    assert "mismo mes" in result["error"]
    assert (await call(store, "get_month", {"month": "2027-01"}))["cleanings"] == []


async def test_money_arguments_are_exact(store):
    await call(store, "add_cleanings", {"rows": [row("2027-01-08", "Calle Sol 4", "Ana", hours=2.5, hourly_rate=12.35)]})

    month = await call(store, "get_month", {"month": "2027-01"})

    assert month["cleanings"][0]["hourly_rate"] == "12.35"
    assert month["totals"][0]["hourly"] == "30.88"


async def test_set_monthly_fee_tool_reports_previous(store):
    args = {"month": "2027-01", "building": "Martín Belda 32", "employee": "Lucía", "amount": 130}
    first = await call(store, "set_monthly_fee", args)
    second = await call(store, "set_monthly_fee", {**args, "amount": 140})

    assert first == {"ok": True, "amount": "130.00", "previous": None}
    assert second == {"ok": True, "amount": "140.00", "previous": "130.00"}


async def test_get_month_returns_totals_as_text(store):
    await january_example(store)

    month = await call(store, "get_month", {"month": "2027-01"})

    assert month["ok"] is True
    assert month["month"] == "2027-01"
    assert {t["employee"]: t["total"] for t in month["totals"]} == {"Ana": "122.00", "Lucía": "130.00"}
    assert month["cleanings"][0] == {
        "id": 1, "day": "2027-01-07", "building": "Martín Belda 32", "employee": "Lucía",
        "pay_mode": "monthly", "hours": None, "hourly_rate": None, "amount": None, "note": None,
    }
    assert month["fees"] == [{"id": 1, "building": "Martín Belda 32", "employee": "Lucía", "amount": "130.00"}]
    assert month["notes"] == [{"id": 1, "employee": "Ana", "text": "Cristales extra", "amount": "20.00"}]


async def test_delete_entry_tool(store):
    await january_example(store)

    deleted = await call(store, "delete_entry", {"kind": "cleaning", "id": 1})
    missing = await call(store, "delete_entry", {"kind": "cleaning", "id": 999})

    assert deleted == {"ok": True, "deleted": "limpieza del 2027-01-07 de Lucía en Martín Belda 32"}
    assert missing["ok"] is False
    assert "No existe" in missing["error"]


async def test_invalid_month_format_is_an_argument_error(store):
    result = await call(store, "get_month", {"month": "enero"})

    assert result["ok"] is False
    assert "Argumentos inválidos" in result["error"]


async def test_invalid_cleaning_data_is_returned_not_logged(store, caplog):
    caplog.set_level(logging.DEBUG)

    result = await call(store, "add_cleanings", {"rows": [row("2027-01-08", "Calle Sol 4", "Marta", hours=2)]})

    assert result["ok"] is False
    assert "No existen" in result["error"]
    assert "Marta" not in caplog.text


async def test_cleaning_tools_unknown_without_store():
    result = await execute_tool("get_month", json.dumps({"month": "2027-01"}), ANA, InMemoryTaskStore())

    assert result == {"ok": False, "error": "Herramienta desconocida: get_month"}


# --- Horas extra y otros trabajos ---


def extra(day: str, kind: str, hours, amount, description="Martín Belda 32", employee="Lucía") -> dict:
    return {"employee": employee, "day": day, "kind": kind, "description": description, "hours": hours, "amount": amount}


async def test_add_extra_work_tool_saves(store):
    result = await call(store, "add_extra_work", {"month": "2027-01", "items": [
        extra("2027-01-12", "overtime", 2.5, 30),
        extra("2027-01-20", "other", None, 45, description="Cristales del portal"),
    ]})

    assert result == {"ok": True, "saved": 2}


async def test_add_extra_work_rejects_mixed_months(store):
    result = await call(store, "add_extra_work", {"month": "2027-01", "items": [
        extra("2027-01-12", "overtime", 2, 30), extra("2027-02-02", "overtime", 1, 15),
    ]})

    assert result["ok"] is False and "no es del mes" in result["error"]
    assert (await call(store, "get_month", {"month": "2027-01"}))["extras"] == []


@pytest.mark.parametrize("item", [extra("2027-01-12", "overtime", None, 30), extra("2027-01-12", "other", 2, 30)])
async def test_add_extra_work_validates_hours(store, item):
    result = await call(store, "add_extra_work", {"month": "2027-01", "items": [item]})

    assert result["ok"] is False and "horas" in result["error"]
    assert (await call(store, "get_month", {"month": "2027-01"}))["extras"] == []


async def test_get_month_lists_extras_with_ids_and_totals(store):
    await call(store, "add_extra_work", {"month": "2027-01", "items": [extra("2027-01-12", "overtime", 2.5, 30)]})

    month = await call(store, "get_month", {"month": "2027-01"})

    assert month["extras"] == [{
        "id": 1, "employee": "Lucía", "day": "2027-01-12", "kind": "overtime",
        "description": "Martín Belda 32", "hours": "2.50", "amount": "30.00",
    }]
    lucia = next(t for t in month["totals"] if t["employee"] == "Lucía")
    assert lucia["extras"] == "30.00" and lucia["total"] == "30.00"


async def test_delete_entry_accepts_extra(store):
    await call(store, "add_extra_work", {"month": "2027-01", "items": [extra("2027-01-12", "overtime", 2.5, 30)]})

    deleted = await call(store, "delete_entry", {"kind": "extra", "id": 1})
    missing = await call(store, "delete_entry", {"kind": "extra", "id": 1})

    assert deleted["ok"] is True and "hora extra de Lucía" in deleted["deleted"]
    assert missing == {"ok": False, "error": "No existe ningún trabajo extra con id 1"}

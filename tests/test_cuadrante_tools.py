"""Hito 16: herramientas cuadrante_pdf y plantilla_* (Postgres + Drive falso + PDF real)."""

import json
from contextlib import nullcontext
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.ai.cuadrante_tools import CUADRANTE_TOOL_DEFINITIONS, CuadranteAccess
from app.ai.drive_tools import DriveAccess
from app.ai.tools import execute_tool
from app.domain.cleanings import CleaningInput
from app.infrastructure.cleaning_store import PostgresCleaningStore
from app.infrastructure.db import make_engine, make_session_factory
from app.infrastructure.drive_mcp import McpDrive
from app.infrastructure.pdf_render import default_template
from app.infrastructure.task_store import InMemoryTaskStore
from app.infrastructure.template_store import PostgresTemplateStore
from tests.fake_drive_server import ROOT, make_fake_drive

pytestmark = pytest.mark.anyio

ANA = "34600000001"
JAN = date(2027, 1, 1)
TABLES = "employees, buildings, cleanings, monthly_fees, employee_notes, cuadrante_templates"


@pytest.fixture
async def access(pg_url):
    engine = make_engine(pg_url)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    sessions = make_session_factory(engine)
    cleanings = PostgresCleaningStore(sessions)
    await cleanings.add_employee(ANA, "Ana")
    await cleanings.add_building(ANA, "Calle Sol 4", "hourly", None, Decimal("12"))
    tuesdays = [JAN + timedelta(d) for d in range(31) if (JAN + timedelta(d)).weekday() == 1]
    await cleanings.save_month(ANA, JAN, [
        CleaningInput(day, "Calle Sol 4", "Ana", hours=Decimal("2")) for day in tuesdays
    ])
    server, files = make_fake_drive()
    drive = DriveAccess(McpDrive(lambda: nullcontext(server)), ROOT)
    result = CuadranteAccess(cleanings, PostgresTemplateStore(sessions), drive)
    result.files = files  # el "Drive" falso, para comprobarlo
    yield result
    await engine.dispose()


async def call(access, name: str, args: dict) -> dict:
    return await execute_tool(name, json.dumps(args), ANA, InMemoryTaskStore(), cuadrante=access)


def live(access, title: str) -> list[dict]:
    """Archivos con ese nombre que NO están en la Papelera de Kompai."""
    bins = {i for i, f in access.files.items() if f["title"] == "Papelera"}
    return [f for f in access.files.values() if f["title"] == title and f["parentId"] not in bins]


def test_tool_names():
    assert [t["name"] for t in CUADRANTE_TOOL_DEFINITIONS] == [
        "cuadrante_pdf", "plantilla_ver", "plantilla_editar", "plantilla_deshacer",
    ]
    assert all(t["strict"] for t in CUADRANTE_TOOL_DEFINITIONS)


async def test_pdf_is_uploaded_to_month_folder(access):
    result = await call(access, "cuadrante_pdf", {"employee": "ana", "month": "2027-01"})

    assert result["ok"] is True
    assert result["file"]["name"] == "Ana.pdf"
    assert result["file"]["folder"] == "Enero 2027"
    assert result["replaced"] is False
    [pdf] = live(access, "Ana.pdf")
    assert pdf["mimeType"] == "application/pdf"
    assert pdf["content"].startswith(b"%PDF")
    [folder] = live(access, "Enero 2027")
    assert pdf["parentId"] == folder["id"] and folder["parentId"] == ROOT


async def test_second_pdf_replaces_the_first_into_the_bin(access):
    await call(access, "cuadrante_pdf", {"employee": "Ana", "month": "2027-01"})

    result = await call(access, "cuadrante_pdf", {"employee": "Ana", "month": "2027-01"})

    assert result["replaced"] is True
    assert len(live(access, "Ana.pdf")) == 1
    assert len([f for f in access.files.values() if f["title"] == "Ana.pdf"]) == 2  # el viejo, en Papelera


async def test_unknown_employee_uploads_nothing(access):
    result = await call(access, "cuadrante_pdf", {"employee": "Pepa", "month": "2027-01"})

    assert result["ok"] is False and "Pepa" in result["error"]
    assert not any(f["title"].endswith(".pdf") for f in access.files.values())


async def test_view_has_no_logo(access):
    result = await call(access, "plantilla_ver", {})

    assert result["ok"] is True and "{{ total }}" in result["html"]
    assert "base64" not in result["html"]


async def test_edit_saves_a_valid_change_and_the_pdf_uses_it(access):
    result = await call(access, "plantilla_editar", {
        "edits": [{"find": "<h1>CUADRANTE MENSUAL</h1>", "replace": "<h1>CUADRANTE DEL MES</h1>"}],
        "note": "título",
    })

    assert result == {"ok": True, "version": 1}
    assert "CUADRANTE DEL MES" in await access.templates.current(ANA)


async def test_edit_that_breaks_the_template_is_not_saved(access):
    result = await call(access, "plantilla_editar", {
        "edits": [{"find": "{{ total }}", "replace": ""}], "note": "quitar total",
    })

    assert result["ok"] is False and "Falta" in result["error"]
    assert await access.templates.current(ANA) == default_template()


async def test_edit_with_missing_or_repeated_text_fails(access):
    missing = await call(access, "plantilla_editar", {
        "edits": [{"find": "no existe en la plantilla", "replace": "x"}], "note": "x",
    })
    repeated = await call(access, "plantilla_editar", {
        "edits": [{"find": "<td>", "replace": "<td >"}], "note": "x",
    })

    assert missing["ok"] is False and "No encuentro" in missing["error"]
    assert repeated["ok"] is False and "veces" in repeated["error"]
    assert await access.templates.current(ANA) == default_template()


async def test_undo_restores_the_previous_design(access):
    await call(access, "plantilla_editar", {
        "edits": [{"find": "<h1>CUADRANTE MENSUAL</h1>", "replace": "<h1>OTRO</h1>"}], "note": "x",
    })

    assert await call(access, "plantilla_deshacer", {}) == {"ok": True, "undone": True}
    assert await access.templates.current(ANA) == default_template()
    assert await call(access, "plantilla_deshacer", {}) == {"ok": True, "undone": False}


async def test_without_access_the_tools_do_not_exist():
    result = await execute_tool("cuadrante_pdf", "{}", ANA, InMemoryTaskStore())
    assert result == {"ok": False, "error": "Herramienta desconocida: cuadrante_pdf"}

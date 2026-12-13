"""Horas extra: las plantillas ya guardadas reciben la tabla nueva como versión nueva."""

import pytest
from sqlalchemy import text

from app.infrastructure.db import make_engine, make_session_factory
from app.infrastructure.pdf_render import default_template
from app.infrastructure.template_store import PostgresTemplateStore
from scripts.upgrade_template import NEW_PIECES, OLD_PIECES, _lf, upgrade_template

pytestmark = pytest.mark.anyio

ANA = "34600000001"


def old_template(extra_edit: str = "") -> str:
    """La plantilla tal como era antes de las horas extra (con un retoque de la usuaria)."""
    html = _lf(default_template())
    for new, old in zip(NEW_PIECES, OLD_PIECES):
        html = html.replace(new, old)
    return html.replace("CUADRANTE MENSUAL", "CUADRANTE MENSUAL" + extra_edit)


@pytest.fixture
async def templates(pg_url):
    engine = make_engine(pg_url)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE cuadrante_templates RESTART IDENTITY"))
    yield PostgresTemplateStore(make_session_factory(engine))
    await engine.dispose()


def test_old_pieces_are_really_gone_from_the_new_template():
    current = _lf(default_template())
    assert all(new in current for new in NEW_PIECES)
    assert all(old not in current for old in OLD_PIECES)


async def test_without_versions_there_is_nothing_to_do(templates):
    assert await upgrade_template(templates, ANA, apply=True) == "sin versiones"


async def test_saved_old_template_is_upgraded_keeping_the_user_edit(templates):
    await templates.save(ANA, old_template(" (Cabra)"), "título")

    assert await upgrade_template(templates, ANA, apply=True) == "actualizada"

    html = await templates.current(ANA)
    assert "overtime" in html and "CUADRANTE MENSUAL (Cabra)" in html
    assert await upgrade_template(templates, ANA, apply=True) == "ya actualizada"


async def test_dry_run_saves_nothing(templates):
    await templates.save(ANA, old_template(), "v1")

    assert await upgrade_template(templates, ANA, apply=False) == "actualizada"
    assert "overtime" not in await templates.current(ANA)


async def test_edited_block_is_left_alone(templates):
    edited = old_template().replace("HORAS REALIZADAS", "HORAS HECHAS")
    await templates.save(ANA, edited, "cambio en horas extra")

    assert await upgrade_template(templates, ANA, apply=True) == "no encontrado"
    assert await templates.current(ANA) == edited


async def test_template_that_no_longer_fits_is_reported_not_saved(templates):
    # Un diseño que no pasa la comprobación (aquí, sin el total): se informa, no se guarda
    # y el script sigue con las demás cuentas (no revienta a mitad).
    tall = old_template().replace("{{ total }}", "")
    await templates.save(ANA, tall, "filas altas")

    status = await upgrade_template(templates, ANA, apply=True)

    assert status.startswith("no válida")
    assert await templates.current(ANA) == tall

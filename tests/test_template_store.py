"""Hito 16: versiones de la plantilla del cuadrante en Postgres."""

import pytest
from sqlalchemy import text

from app.infrastructure.db import make_engine, make_session_factory
from app.infrastructure.pdf_render import default_template
from app.infrastructure.template_store import PostgresTemplateStore

pytestmark = pytest.mark.anyio

ANA = "34600000001"
LUIS = "34600000002"


@pytest.fixture
async def store(pg_url):
    engine = make_engine(pg_url)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE cuadrante_templates RESTART IDENTITY"))
    yield PostgresTemplateStore(make_session_factory(engine))
    await engine.dispose()


async def test_without_versions_uses_the_default(store):
    assert await store.current(ANA) == default_template()


async def test_save_and_current(store):
    assert await store.save(ANA, "<p>v1</p>", "negrita") == 1
    assert await store.save(ANA, "<p>v2</p>", "columna") == 2
    assert await store.current(ANA) == "<p>v2</p>"


async def test_undo_goes_back_and_then_to_default(store):
    await store.save(ANA, "<p>v1</p>", "a")
    await store.save(ANA, "<p>v2</p>", "b")

    assert await store.undo(ANA) is True
    assert await store.current(ANA) == "<p>v1</p>"
    assert await store.undo(ANA) is True
    assert await store.current(ANA) == default_template()
    assert await store.undo(ANA) is False


async def test_users_do_not_share_templates(store):
    await store.save(ANA, "<p>de Ana</p>", "x")
    assert await store.current(LUIS) == default_template()
    assert await store.undo(LUIS) is False
    assert await store.current(ANA) == "<p>de Ana</p>"

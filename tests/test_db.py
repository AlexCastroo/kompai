"""Base de datos: la migración y la comprobación de conexión (Hito 6)."""

import pytest
from sqlalchemy import inspect

from app.infrastructure.db import make_engine

pytestmark = pytest.mark.anyio


async def test_migration_creates_tasks_table(pg_url):
    engine = make_engine(pg_url)
    async with engine.connect() as conn:
        columns = await conn.run_sync(
            lambda c: {col["name"] for col in inspect(c).get_columns("tasks")}
        )
    await engine.dispose()

    assert columns == {
        "id", "user_id", "title", "due_date", "due_time", "notes", "done", "created_at",
    }

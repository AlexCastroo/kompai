"""Base de datos: la migración y la comprobación de conexión (Hito 6)."""

import pytest
from sqlalchemy import inspect

from app.infrastructure.db import DatabaseUnavailableError, check_database, make_engine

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


async def test_check_database_fails_with_clear_message():
    engine = make_engine("postgresql+asyncpg://x:secreta@127.0.0.1:1/x")  # puerto cerrado
    with pytest.raises(DatabaseUnavailableError, match="docker compose up -d") as error:
        await check_database(engine)
    await engine.dispose()

    assert "secreta" not in str(error.value)  # nunca la URL: lleva la contraseña


async def test_check_database_passes_when_postgres_is_up(pg_url):
    engine = make_engine(pg_url)
    await check_database(engine)  # no lanza
    await engine.dispose()

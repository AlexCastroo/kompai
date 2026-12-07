"""Base de datos: la migración y la comprobación de conexión (Hito 6)."""

import json

import pytest
from sqlalchemy import inspect, text

from app.ai.tools import execute_tool
from app.infrastructure.db import (
    DatabaseUnavailableError,
    check_database,
    make_engine,
    make_session_factory,
)
from app.infrastructure.task_store import PostgresTaskStore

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


async def test_database_errors_do_not_log_personal_data(pg_url, caplog):
    # Postgres rechaza el carácter nulo (\x00) en un texto. Por defecto SQLAlchemy
    # mete los VALORES de la consulta en el mensaje de error, y execute_tool lo
    # registra: el número y el título de la usuaria acabarían en el log.
    engine = make_engine(pg_url)
    store = PostgresTaskStore(make_session_factory(engine))
    args = {"title": "a\x00b cita privada", "due_date": None, "due_time": None, "notes": None}

    result = await execute_tool("create_task", json.dumps(args), user_id="34699999999", store=store)
    await engine.dispose()

    assert result["ok"] is False
    assert "34699999999" not in caplog.text
    assert "cita privada" not in caplog.text


async def test_check_database_fails_if_migrations_are_missing(pg_url):
    # La base "postgres" existe pero nunca se ha migrado (no tiene la tabla tasks).
    # Mejor no arrancar que fallar con cada mensaje ("Error interno").
    engine = make_engine(pg_url.rsplit("/", 1)[0] + "/postgres")
    with pytest.raises(DatabaseUnavailableError, match="alembic upgrade head"):
        await check_database(engine)
    await engine.dispose()


async def test_migration_creates_messages_table(pg_url):
    engine = make_engine(pg_url)
    async with engine.connect() as conn:
        columns = await conn.run_sync(
            lambda c: {col["name"] for col in inspect(c).get_columns("messages")}
        )
    await engine.dispose()

    assert columns == {"id", "user_id", "role", "text", "at"}


async def test_pgvector_extension_is_available(pg_url):
    # Preparación para los embeddings: la imagen pgvector/pgvector trae la
    # extensión "vector". Aún no se activa (CREATE EXTENSION): lo hará el primer
    # hito que la use, con su migración.
    engine = make_engine(pg_url)
    async with engine.connect() as conn:
        available = await conn.scalar(
            text("SELECT count(*) FROM pg_available_extensions WHERE name = 'vector'")
        )
    await engine.dispose()

    assert available == 1

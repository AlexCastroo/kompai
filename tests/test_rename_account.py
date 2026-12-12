"""Hito 11: pasar los datos guardados con un número a una cuenta ("alex")."""

from decimal import Decimal

import pytest
from sqlalchemy import text

from app.infrastructure.cleaning_store import PostgresCleaningStore
from app.infrastructure.db import Base, make_engine, make_session_factory
from scripts.rename_account import TABLES, rename_account

pytestmark = pytest.mark.anyio

PHONE = "34600000001"
OTHER = "34600000009"


@pytest.fixture
async def sessions(pg_url):
    engine = make_engine(pg_url)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
    yield make_session_factory(engine)
    await engine.dispose()


async def _seed(sessions, user: str) -> None:
    store = PostgresCleaningStore(sessions)
    await store.add_employee(user, "Lucía")
    await store.add_building(user, "Martín Belda 32", "monthly", None, Decimal("130"))
    async with sessions() as session, session.begin():
        await session.execute(text("INSERT INTO tasks (user_id, title) VALUES (:u, 'Comprar lejía')"), {"u": user})
        await session.execute(
            text("INSERT INTO messages (user_id, role, text, at) VALUES (:u, 'user', 'hola', now())"), {"u": user}
        )


async def _owners(sessions, table: str) -> set[str]:
    async with sessions() as session:
        return set((await session.scalars(text(f"SELECT DISTINCT user_id FROM {table}"))).all())


def test_every_table_with_user_id_is_renamed():
    # Si una tabla nueva lleva user_id y se olvida aquí, sus datos se quedarían atrás.
    with_user = {t.name for t in Base.metadata.sorted_tables if "user_id" in t.columns}
    assert with_user == set(TABLES)


async def test_dry_run_counts_and_changes_nothing(sessions):
    await _seed(sessions, PHONE)

    counts = await rename_account(sessions, PHONE, "alex", apply=False)

    assert counts["tasks"] == 1 and counts["messages"] == 1 and counts["employees"] == 1
    assert await _owners(sessions, "tasks") == {PHONE}


async def test_apply_moves_every_table_and_leaves_others(sessions):
    await _seed(sessions, PHONE)
    await _seed(sessions, OTHER)

    await rename_account(sessions, PHONE, "alex", apply=True)

    for table in ("tasks", "messages", "employees", "buildings"):
        assert await _owners(sessions, table) == {"alex", OTHER}


async def test_refuses_if_new_account_has_data(sessions):
    await _seed(sessions, PHONE)
    await _seed(sessions, "alex")

    with pytest.raises(ValueError, match="ya tiene datos"):
        await rename_account(sessions, PHONE, "alex", apply=True)
    assert await _owners(sessions, "tasks") == {PHONE, "alex"}


async def test_refuses_invalid_account_name(sessions):
    with pytest.raises(ValueError, match="nombre"):
        await rename_account(sessions, PHONE, "Alex Castro", apply=True)

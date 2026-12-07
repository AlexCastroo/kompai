"""Tests de CONTRATO del historial: los mismos contra memoria y Postgres (Hitos 5 y 7)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from app.domain.conversation import ChatMessage
from app.infrastructure.conversation_store import (
    InMemoryConversationStore,
    PostgresConversationStore,
)
from app.infrastructure.db import make_engine, make_session_factory

pytestmark = pytest.mark.anyio  # el almacén es async

MADRID = ZoneInfo("Europe/Madrid")
ANA = "34600000001"
BEA = "34600000002"


def at(h: int, m: int = 0) -> datetime:
    return datetime(2026, 11, 25, h, m, tzinfo=MADRID)


LIMITS = {"max_messages": 10, "idle": timedelta(hours=6)}


async def _empty_postgres(url: str):
    engine = make_engine(url)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE messages RESTART IDENTITY"))
    return engine


@pytest.fixture(params=["memoria", "postgres"])
async def store(request):
    if request.param == "memoria":
        yield InMemoryConversationStore(**LIMITS)
        return
    # getfixturevalue: solo los casos [postgres] se saltan si no hay Postgres.
    engine = await _empty_postgres(request.getfixturevalue("pg_url"))
    yield PostgresConversationStore(make_session_factory(engine), **LIMITS)
    await engine.dispose()


async def test_recent_returns_messages_in_order(store):
    await store.add_messages(ANA, [ChatMessage("user", "Mañana a las 12 voy a la cooperativa", at(9))])
    await store.add_messages(ANA, [ChatMessage("assistant", "Apuntado ✅", at(9, 1))])

    assert [(m.role, m.text) for m in await store.recent(ANA, at(9, 5))] == [
        ("user", "Mañana a las 12 voy a la cooperativa"),
        ("assistant", "Apuntado ✅"),
    ]


async def test_keeps_only_the_last_max_messages(store):
    for i in range(12):
        await store.add_messages(ANA, [ChatMessage("user", f"m{i}", at(9, i))])

    texts = [m.text for m in await store.recent(ANA, at(10))]

    assert texts == [f"m{i}" for i in range(2, 12)]


async def test_long_silence_starts_a_new_conversation(store):
    await store.add_messages(ANA, [ChatMessage("user", "Hola", at(9))])

    # 6 h y 1 min después del último mensaje: conversación nueva.
    assert await store.recent(ANA, at(15, 1)) == []

    await store.add_messages(ANA, [ChatMessage("user", "Otra vez", at(15, 1))])
    assert [m.text for m in await store.recent(ANA, at(15, 2))] == ["Otra vez"]


async def test_exactly_idle_time_keeps_history(store):
    await store.add_messages(ANA, [ChatMessage("user", "Hola", at(9))])

    assert [m.text for m in await store.recent(ANA, at(15))] == ["Hola"]


async def test_gap_is_measured_from_the_last_message(store):
    # La conversación empezó hace 10 h y media, pero sigue viva: el último mensaje es de hace 5 h y media.
    await store.add_messages(ANA, [ChatMessage("user", "Primero", at(9))])
    await store.add_messages(ANA, [ChatMessage("user", "Segundo", at(14))])

    assert [m.text for m in await store.recent(ANA, at(19, 30))] == ["Primero", "Segundo"]


async def test_users_do_not_see_each_other(store):
    await store.add_messages(ANA, [ChatMessage("user", "Soy Ana", at(9))])

    assert await store.recent(BEA, at(9, 1)) == []


async def test_recent_returns_a_copy(store):
    # Quien lee el historial no puede estropear el almacén por accidente.
    await store.add_messages(ANA, [ChatMessage("user", "Hola", at(9))])

    (await store.recent(ANA, at(9, 1))).clear()

    assert len(await store.recent(ANA, at(9, 1))) == 1


async def test_idle_gap_uses_real_time_across_daylight_saving_change(store):
    # 25/10/2026, 3:00 → 2:00: cambio al horario de invierno (se "repite" una hora).
    # De 00:00 (verano, UTC+2) a 05:30 (invierno, UTC+1) pasan 6 h 30 REALES,
    # aunque el reloj solo marque 5 h 30. Debe empezar una conversación nueva.
    await store.add_messages(ANA, [ChatMessage("user", "Hola", datetime(2026, 10, 25, 0, 0, tzinfo=MADRID))])

    assert await store.recent(ANA, datetime(2026, 10, 25, 5, 30, tzinfo=MADRID)) == []


async def test_same_time_keeps_insertion_order(store):
    # remember() guarda pregunta y respuesta con la MISMA hora: el orden debe
    # ser el de inserción, nunca la respuesta antes que la pregunta.
    t = at(9)
    await store.add_messages(ANA, [
        ChatMessage("user", "¿Y a qué hora?", t),
        ChatMessage("assistant", "A las 12", t),
    ])

    assert [m.role for m in await store.recent(ANA, at(9, 1))] == ["user", "assistant"]


async def test_add_messages_is_all_or_nothing(pg_url):
    # Postgres rechaza el carácter nulo: el 2º mensaje falla y el 1º NO debe
    # quedarse suelto (una pregunta sin respuesta en el historial).
    engine = await _empty_postgres(pg_url)
    store = PostgresConversationStore(make_session_factory(engine), **LIMITS)
    try:
        with pytest.raises(Exception):
            await store.add_messages(ANA, [
                ChatMessage("user", "Hola", at(9)),
                ChatMessage("assistant", "a\x00b", at(9)),
            ])
        assert await store.recent(ANA, at(9, 1)) == []
    finally:
        await engine.dispose()


async def test_history_survives_a_new_store_instance(pg_url):
    # Simula un reinicio del servidor (opción B: se guarda en Postgres).
    first, second = await _empty_postgres(pg_url), make_engine(pg_url)
    try:
        await PostgresConversationStore(make_session_factory(first), **LIMITS).add_messages(
            ANA, [ChatMessage("user", "Mañana a las 12 voy a la cooperativa", at(9))])
        recent = await PostgresConversationStore(make_session_factory(second), **LIMITS).recent(
            ANA, at(9, 5))
    finally:
        await first.dispose()
        await second.dispose()

    assert [m.text for m in recent] == ["Mañana a las 12 voy a la cooperativa"]


async def test_old_conversation_is_not_mixed_with_the_new_one(store):
    # Opción B: lo de la mañana sigue guardado, pero tras un silencio de más de
    # 6 h es OTRA conversación: no debe mezclarse con la de la tarde.
    await store.add_messages(ANA, [ChatMessage("user", "Mañana", at(9))])
    await store.add_messages(ANA, [ChatMessage("user", "Tarde 1", at(16))])
    await store.add_messages(ANA, [ChatMessage("user", "Tarde 2", at(16, 5))])

    assert [m.text for m in await store.recent(ANA, at(16, 10))] == ["Tarde 1", "Tarde 2"]

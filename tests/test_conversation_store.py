"""Tests del historial de conversación en memoria (Hito 5)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.domain.conversation import ChatMessage
from app.infrastructure.conversation_store import InMemoryConversationStore

pytestmark = pytest.mark.anyio  # el almacén es async

MADRID = ZoneInfo("Europe/Madrid")
ANA = "34600000001"
BEA = "34600000002"


def at(h: int, m: int = 0) -> datetime:
    return datetime(2026, 11, 25, h, m, tzinfo=MADRID)


def make() -> InMemoryConversationStore:
    return InMemoryConversationStore(max_messages=10, idle=timedelta(hours=6))


async def test_recent_returns_messages_in_order():
    store = make()
    await store.add_messages(ANA, [ChatMessage("user", "Mañana a las 12 voy a la cooperativa", at(9))])
    await store.add_messages(ANA, [ChatMessage("assistant", "Apuntado ✅", at(9, 1))])

    assert [(m.role, m.text) for m in await store.recent(ANA, at(9, 5))] == [
        ("user", "Mañana a las 12 voy a la cooperativa"),
        ("assistant", "Apuntado ✅"),
    ]


async def test_keeps_only_the_last_max_messages():
    store = make()
    for i in range(12):
        await store.add_messages(ANA, [ChatMessage("user", f"m{i}", at(9, i))])

    texts = [m.text for m in await store.recent(ANA, at(10))]

    assert texts == [f"m{i}" for i in range(2, 12)]


async def test_long_silence_starts_a_new_conversation():
    store = make()
    await store.add_messages(ANA, [ChatMessage("user", "Hola", at(9))])

    # 6 h y 1 min después del último mensaje: conversación nueva.
    assert await store.recent(ANA, at(15, 1)) == []

    await store.add_messages(ANA, [ChatMessage("user", "Otra vez", at(15, 1))])
    assert [m.text for m in await store.recent(ANA, at(15, 2))] == ["Otra vez"]


async def test_exactly_idle_time_keeps_history():
    store = make()
    await store.add_messages(ANA, [ChatMessage("user", "Hola", at(9))])

    assert [m.text for m in await store.recent(ANA, at(15))] == ["Hola"]


async def test_gap_is_measured_from_the_last_message():
    # La conversación empezó hace 10 h y media, pero sigue viva: el último mensaje es de hace 5 h y media.
    store = make()
    await store.add_messages(ANA, [ChatMessage("user", "Primero", at(9))])
    await store.add_messages(ANA, [ChatMessage("user", "Segundo", at(14))])

    assert [m.text for m in await store.recent(ANA, at(19, 30))] == ["Primero", "Segundo"]


async def test_users_do_not_see_each_other():
    store = make()
    await store.add_messages(ANA, [ChatMessage("user", "Soy Ana", at(9))])

    assert await store.recent(BEA, at(9, 1)) == []


async def test_recent_returns_a_copy():
    # Quien lee el historial no puede estropear el almacén por accidente.
    store = make()
    await store.add_messages(ANA, [ChatMessage("user", "Hola", at(9))])

    (await store.recent(ANA, at(9, 1))).clear()

    assert len(await store.recent(ANA, at(9, 1))) == 1


async def test_idle_gap_uses_real_time_across_daylight_saving_change():
    # 25/10/2026, 3:00 → 2:00: cambio al horario de invierno (se "repite" una hora).
    # De 00:00 (verano, UTC+2) a 05:30 (invierno, UTC+1) pasan 6 h 30 REALES,
    # aunque el reloj solo marque 5 h 30. Debe empezar una conversación nueva.
    store = make()
    await store.add_messages(ANA, [ChatMessage("user", "Hola", datetime(2026, 10, 25, 0, 0, tzinfo=MADRID))])

    assert await store.recent(ANA, datetime(2026, 10, 25, 5, 30, tzinfo=MADRID)) == []

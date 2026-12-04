from datetime import date, time

from app.infrastructure.task_store import InMemoryTaskStore

import pytest

pytestmark = pytest.mark.anyio  # tests asíncronos: el almacén es async

ANA = "34600000001"
LUIS = "34600000002"


async def test_add_assigns_incremental_ids():
    store = InMemoryTaskStore()

    first = await store.add(ANA, "Ir a Correos")
    second = await store.add(ANA, "Comprar comida", due_date=date(2026, 11, 25))

    assert (first.id, second.id) == (1, 2)
    assert second.due_date == date(2026, 11, 25)
    assert second.done is False


async def test_list_only_returns_tasks_of_that_user():
    store = InMemoryTaskStore()
    await store.add(ANA, "Tarea de Ana")
    await store.add(LUIS, "Tarea de Luis")

    assert [t.title for t in await store.list(ANA)] == ["Tarea de Ana"]


async def test_list_filters_by_date_and_hides_done_by_default():
    store = InMemoryTaskStore()
    tomorrow = date(2026, 11, 25)
    await store.add(ANA, "Mañana", due_date=tomorrow)
    await store.add(ANA, "Sin fecha")
    done = await store.add(ANA, "Mañana, ya hecha", due_date=tomorrow)
    await store.complete(ANA, done.id)

    assert [t.title for t in await store.list(ANA, on_date=tomorrow)] == ["Mañana"]
    assert len(await store.list(ANA, on_date=tomorrow, include_done=True)) == 2


async def test_list_is_sorted_by_date_and_time_with_undated_last():
    store = InMemoryTaskStore()
    await store.add(ANA, "Sin fecha")
    await store.add(ANA, "Tarde", due_date=date(2026, 11, 25), due_time=time(18, 0))
    await store.add(ANA, "Mañana temprano", due_date=date(2026, 11, 25), due_time=time(9, 0))

    assert [t.title for t in await store.list(ANA)] == ["Mañana temprano", "Tarde", "Sin fecha"]


async def test_complete_marks_task_as_done():
    store = InMemoryTaskStore()
    task = await store.add(ANA, "Ir a Correos")

    completed = await store.complete(ANA, task.id)

    assert completed is not None and completed.done is True


async def test_cannot_complete_another_users_task():
    store = InMemoryTaskStore()
    task = await store.add(ANA, "Tarea de Ana")

    assert await store.complete(LUIS, task.id) is None
    assert (await store.list(ANA))[0].done is False


async def test_complete_unknown_task_returns_none():
    assert await InMemoryTaskStore().complete(ANA, 999) is None


async def test_update_changes_only_the_given_fields():
    # None = "no cambiar": el título y las notas se conservan.
    store = InMemoryTaskStore()
    task = await store.add("ana", "Ir al médico", notes="Llevar la tarjeta")

    updated = await store.update("ana", task.id, due_date=date(2026, 11, 26), due_time=time(10, 0))

    # Comparamos valores (no "is"): Postgres devuelve un objeto nuevo.
    assert updated is not None and updated.id == task.id
    assert (updated.title, updated.due_date, updated.due_time, updated.notes) == (
        "Ir al médico", date(2026, 11, 26), time(10, 0), "Llevar la tarjeta")


async def test_cannot_update_another_users_task():
    store = InMemoryTaskStore()
    task = await store.add("ana", "Ir al médico")

    assert await store.update("luis", task.id, title="Hackeada") is None
    assert (await store.list("ana"))[0].title == "Ir al médico"  # releída: no ha cambiado


async def test_update_unknown_task_returns_none():
    assert await InMemoryTaskStore().update("ana", 99, title="X") is None

from datetime import date, time

from app.infrastructure.task_store import InMemoryTaskStore

ANA = "34600000001"
LUIS = "34600000002"


def test_add_assigns_incremental_ids():
    store = InMemoryTaskStore()

    first = store.add(ANA, "Ir a Correos")
    second = store.add(ANA, "Comprar comida", due_date=date(2026, 11, 25))

    assert (first.id, second.id) == (1, 2)
    assert second.due_date == date(2026, 11, 25)
    assert second.done is False


def test_list_only_returns_tasks_of_that_user():
    store = InMemoryTaskStore()
    store.add(ANA, "Tarea de Ana")
    store.add(LUIS, "Tarea de Luis")

    assert [t.title for t in store.list(ANA)] == ["Tarea de Ana"]


def test_list_filters_by_date_and_hides_done_by_default():
    store = InMemoryTaskStore()
    tomorrow = date(2026, 11, 25)
    store.add(ANA, "Mañana", due_date=tomorrow)
    store.add(ANA, "Sin fecha")
    done = store.add(ANA, "Mañana, ya hecha", due_date=tomorrow)
    store.complete(ANA, done.id)

    assert [t.title for t in store.list(ANA, on_date=tomorrow)] == ["Mañana"]
    assert len(store.list(ANA, on_date=tomorrow, include_done=True)) == 2


def test_list_is_sorted_by_date_and_time_with_undated_last():
    store = InMemoryTaskStore()
    store.add(ANA, "Sin fecha")
    store.add(ANA, "Tarde", due_date=date(2026, 11, 25), due_time=time(18, 0))
    store.add(ANA, "Mañana temprano", due_date=date(2026, 11, 25), due_time=time(9, 0))

    assert [t.title for t in store.list(ANA)] == ["Mañana temprano", "Tarde", "Sin fecha"]


def test_complete_marks_task_as_done():
    store = InMemoryTaskStore()
    task = store.add(ANA, "Ir a Correos")

    completed = store.complete(ANA, task.id)

    assert completed is not None and completed.done is True


def test_cannot_complete_another_users_task():
    store = InMemoryTaskStore()
    task = store.add(ANA, "Tarea de Ana")

    assert store.complete(LUIS, task.id) is None
    assert store.list(ANA)[0].done is False


def test_complete_unknown_task_returns_none():
    assert InMemoryTaskStore().complete(ANA, 999) is None


def test_update_changes_only_the_given_fields():
    # None = "no cambiar": el título y las notas se conservan.
    store = InMemoryTaskStore()
    task = store.add("ana", "Ir al médico", notes="Llevar la tarjeta")

    updated = store.update("ana", task.id, due_date=date(2026, 11, 26), due_time=time(10, 0))

    assert updated is task
    assert (task.title, task.due_date, task.due_time, task.notes) == (
        "Ir al médico", date(2026, 11, 26), time(10, 0), "Llevar la tarjeta")


def test_cannot_update_another_users_task():
    store = InMemoryTaskStore()
    task = store.add("ana", "Ir al médico")

    assert store.update("luis", task.id, title="Hackeada") is None
    assert task.title == "Ir al médico"


def test_update_unknown_task_returns_none():
    assert InMemoryTaskStore().update("ana", 99, title="X") is None

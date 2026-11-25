from datetime import date, time
from itertools import count

from app.domain.tasks import Task


class InMemoryTaskStore:
    """Guarda las tareas en un diccionario de Python.

    ⚠️ Temporal (Hito 4): si se reinicia el servidor, las tareas se pierden.
    En la Fase 4 se sustituirá por un almacén con PostgreSQL que tenga estos
    mismos métodos, así que el resto del código no tendrá que cambiar.
    """

    def __init__(self) -> None:
        self._tasks: dict[int, Task] = {}
        self._next_id = count(start=1)

    def add(
        self,
        user_id: str,
        title: str,
        due_date: date | None = None,
        due_time: time | None = None,
        notes: str | None = None,
    ) -> Task:
        task = Task(
            id=next(self._next_id),
            user_id=user_id,
            title=title,
            due_date=due_date,
            due_time=due_time,
            notes=notes,
        )
        self._tasks[task.id] = task
        return task

    def list(
        self, user_id: str, on_date: date | None = None, include_done: bool = False
    ) -> list[Task]:
        tasks = [
            t
            for t in self._tasks.values()
            if t.user_id == user_id
            and (include_done or not t.done)
            and (on_date is None or t.due_date == on_date)
        ]
        # Primero por fecha y hora; las tareas sin fecha u hora, al final.
        return sorted(
            tasks,
            key=lambda t: (t.due_date or date.max, t.due_time or time.max, t.id),
        )

    def update(
        self,
        user_id: str,
        task_id: int,
        title: str | None = None,
        due_date: date | None = None,
        due_time: time | None = None,
        notes: str | None = None,
    ) -> Task | None:
        """Cambia los campos indicados; None = no cambiar.

        Devuelve None si la tarea no existe o es de otra usuaria.
        """
        task = self._tasks.get(task_id)
        if task is None or task.user_id != user_id:
            return None
        if title is not None:
            task.title = title
        if due_date is not None:
            task.due_date = due_date
        if due_time is not None:
            task.due_time = due_time
        if notes is not None:
            task.notes = notes
        return task

    def complete(self, user_id: str, task_id: int) -> Task | None:
        """Marca la tarea como hecha. Devuelve None si no existe o es de otra usuaria."""
        task = self._tasks.get(task_id)
        if task is None or task.user_id != user_id:
            return None
        task.done = True
        return task

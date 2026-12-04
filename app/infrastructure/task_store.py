from datetime import date, time
from itertools import count

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.tasks import Task
from app.infrastructure.db import TaskRow


class InMemoryTaskStore:
    """Guarda las tareas en un diccionario de Python.

    Se pierde al reiniciar: la app usa PostgresTaskStore. Este se queda para los
    tests rápidos y los scripts (ask_ai, token_lab). Métodos async aunque no
    esperen nada, para cumplir el mismo contrato (TaskStore) que el de Postgres.
    """

    def __init__(self) -> None:
        self._tasks: dict[int, Task] = {}
        self._next_id = count(start=1)

    async def add(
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

    async def list(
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

    async def update(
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

    async def complete(self, user_id: str, task_id: int) -> Task | None:
        """Marca la tarea como hecha. Devuelve None si no existe o es de otra usuaria."""
        task = self._tasks.get(task_id)
        if task is None or task.user_id != user_id:
            return None
        task.done = True
        return task


class PostgresTaskStore:
    """Guarda las tareas en PostgreSQL: sobreviven a cualquier reinicio.

    Mismo contrato (TaskStore) que InMemoryTaskStore. Abre una sesión por
    operación y devuelve siempre Task (dominio), nunca TaskRow: el resto del
    código no sabe que existe una base de datos.
    """

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(
        self,
        user_id: str,
        title: str,
        due_date: date | None = None,
        due_time: time | None = None,
        notes: str | None = None,
    ) -> Task:
        row = TaskRow(user_id=user_id, title=title, due_date=due_date, due_time=due_time, notes=notes)
        async with self._sessions() as session:
            session.add(row)  # INSERT INTO tasks ...
            await session.commit()
            # id, done y created_at los pone Postgres: hay que leerlos.
            await session.refresh(row)
            return _to_task(row)

    async def list(
        self, user_id: str, on_date: date | None = None, include_done: bool = False
    ) -> list[Task]:
        query = select(TaskRow).where(TaskRow.user_id == user_id)
        if not include_done:
            query = query.where(TaskRow.done.is_(False))
        if on_date is not None:
            query = query.where(TaskRow.due_date == on_date)
        # Mismo orden que el almacén en memoria: sin fecha u hora, al final.
        query = query.order_by(
            TaskRow.due_date.asc().nulls_last(), TaskRow.due_time.asc().nulls_last(), TaskRow.id
        )
        async with self._sessions() as session:
            rows = await session.scalars(query)
            return [_to_task(row) for row in rows]

    async def update(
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
        changes = {"title": title, "due_date": due_date, "due_time": due_time, "notes": notes}
        async with self._sessions() as session:
            row = await _own_row(session, user_id, task_id)
            if row is None:
                return None
            for field, value in changes.items():
                if value is not None:
                    setattr(row, field, value)
            await session.commit()  # UPDATE tasks SET ... (solo lo que cambió)
            return _to_task(row)

    async def complete(self, user_id: str, task_id: int) -> Task | None:
        """Marca la tarea como hecha. Devuelve None si no existe o es de otra usuaria."""
        async with self._sessions() as session:
            row = await _own_row(session, user_id, task_id)
            if row is None:
                return None
            row.done = True
            await session.commit()
            return _to_task(row)


async def _own_row(session: AsyncSession, user_id: str, task_id: int) -> TaskRow | None:
    # Filtramos por id Y user_id: una usuaria nunca puede tocar tareas ajenas.
    query = select(TaskRow).where(TaskRow.id == task_id, TaskRow.user_id == user_id)
    return await session.scalar(query)


def _to_task(row: TaskRow) -> Task:
    """Fila de la base de datos → entidad del dominio."""
    return Task(
        id=row.id,
        user_id=row.user_id,
        title=row.title,
        due_date=row.due_date,
        due_time=row.due_time,
        notes=row.notes,
        done=row.done,
        created_at=row.created_at,
    )

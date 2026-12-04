from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Protocol


@dataclass
class Task:
    """Una tarea pendiente de una usuaria.

    Es una entidad del dominio: no sabe nada de OpenAI, WhatsApp ni bases de datos.
    """

    id: int
    user_id: str  # número de WhatsApp de la usuaria: separa las tareas de cada persona
    title: str
    due_date: date | None = None
    due_time: time | None = None
    notes: str | None = None
    done: bool = False
    created_at: datetime = field(default_factory=datetime.now)


class TaskStore(Protocol):
    """Lo que el agente y las herramientas necesitan de un almacén de tareas.

    Hay dos implementaciones: InMemoryTaskStore (tests rápidos y scripts) y
    PostgresTaskStore (la app). Son asíncronas para que una consulta lenta a la
    base de datos no bloquee al resto de usuarias.
    """

    async def add(
        self,
        user_id: str,
        title: str,
        due_date: date | None = None,
        due_time: time | None = None,
        notes: str | None = None,
    ) -> Task: ...

    async def list(
        self, user_id: str, on_date: date | None = None, include_done: bool = False
    ) -> list[Task]: ...

    async def update(
        self,
        user_id: str,
        task_id: int,
        title: str | None = None,
        due_date: date | None = None,
        due_time: time | None = None,
        notes: str | None = None,
    ) -> Task | None: ...

    async def complete(self, user_id: str, task_id: int) -> Task | None: ...

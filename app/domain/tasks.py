from dataclasses import dataclass, field
from datetime import date, datetime, time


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

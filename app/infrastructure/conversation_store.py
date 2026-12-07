import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.conversation import ChatMessage
from app.infrastructure.db import MessageRow

logger = logging.getLogger(__name__)


def current_conversation(
    messages: list[ChatMessage], now: datetime, idle: timedelta
) -> list[ChatMessage]:
    """De unos mensajes en orden cronológico, solo los de la conversación ACTUAL.

    - Si el último tiene más de `idle` → [] (conversación nueva).
    - Si no, hacia atrás hasta el primer silencio de más de `idle` entre dos
      mensajes: lo anterior es otra conversación, ya cerrada.
    Se mide desde el último mensaje (no desde el primero) para que una
    conversación activa no pierda su principio a mitad.
    """
    if not messages or _gap(messages[-1].at, now) > idle:
        if messages:
            logger.info("Historial reiniciado por inactividad")
        return []
    start = len(messages) - 1
    while start > 0 and _gap(messages[start - 1].at, messages[start].at) <= idle:
        start -= 1
    return messages[start:]


def _gap(earlier: datetime, later: datetime) -> timedelta:
    # Restamos en UTC: con la misma zona horaria, Python resta la hora del reloj
    # e ignora el cambio de horario de verano (el hueco saldría 1 h mal esa noche).
    return later.astimezone(UTC) - earlier.astimezone(UTC)


class InMemoryConversationStore:
    """Historial reciente de cada usuaria (memoria a corto plazo).

    Dos reglas para que el historial no crezca ni arrastre temas viejos:
    - Tope: solo se guardan los `max_messages` últimos mensajes.
    - Inactividad: ver current_conversation().

    Se pierde al reiniciar: la app usa PostgresConversationStore (Hito 7).
    Este se queda para los tests rápidos y los scripts (ask_ai, token_lab).
    """

    def __init__(self, max_messages: int, idle: timedelta) -> None:
        self._max_messages = max_messages
        self._idle = idle
        self._messages: dict[str, list[ChatMessage]] = {}

    @property
    def max_messages(self) -> int:
        return self._max_messages

    async def recent(self, user_id: str, now: datetime) -> list[ChatMessage]:
        """Mensajes recientes en orden cronológico (una copia)."""
        return current_conversation(self._messages.get(user_id, []), now, self._idle)

    async def add_messages(self, user_id: str, messages: list[ChatMessage]) -> None:
        stored = self._messages.setdefault(user_id, [])
        stored.extend(messages)
        # Descartamos los más viejos: el almacén nunca guarda más del tope.
        del stored[: -self._max_messages]


class PostgresConversationStore:
    """Historial en PostgreSQL (Hito 7): sobrevive a los reinicios.

    Opción B: se guardan TODOS los mensajes; recent() solo devuelve los últimos
    max_messages, y ninguno si el último tiene más de `idle` (mismas reglas que
    el de memoria). Devuelve ChatMessage (dominio), nunca MessageRow.
    """

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], max_messages: int, idle: timedelta
    ) -> None:
        self._sessions = sessions
        self._max_messages = max_messages
        self._idle = idle

    @property
    def max_messages(self) -> int:
        return self._max_messages

    async def recent(self, user_id: str, now: datetime) -> list[ChatMessage]:
        # Los más nuevos primero (a igual hora, el último insertado), solo los del tope.
        query = (
            select(MessageRow)
            .where(MessageRow.user_id == user_id)
            .order_by(MessageRow.at.desc(), MessageRow.id.desc())
            .limit(self._max_messages)
        )
        async with self._sessions() as session:
            rows = list(await session.scalars(query))
        # rows viene del más nuevo al más viejo: lo damos la vuelta (cronológico).
        messages = [ChatMessage(role=r.role, text=r.text, at=r.at) for r in reversed(rows)]
        # Opción B: no se borra nada; lo antiguo simplemente no se envía.
        return current_conversation(messages, now, self._idle)

    async def add_messages(self, user_id: str, messages: list[ChatMessage]) -> None:
        rows = [MessageRow(user_id=user_id, role=m.role, text=m.text, at=m.at) for m in messages]
        async with self._sessions() as session:
            # Una transacción: si un INSERT falla, no se guarda ninguno.
            # add_all respeta el orden de la lista → ids crecientes → orden a igual hora.
            session.add_all(rows)
            await session.commit()

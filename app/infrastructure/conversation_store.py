import logging
from datetime import UTC, datetime, timedelta

from app.domain.conversation import ChatMessage

logger = logging.getLogger(__name__)


class InMemoryConversationStore:
    """Historial reciente de cada usuaria (memoria a corto plazo).

    Dos reglas para que el historial no crezca ni arrastre temas viejos:
    - Tope: solo se guardan los `max_messages` últimos mensajes.
    - Inactividad: si el ÚLTIMO mensaje tiene más de `idle`, la conversación
      empieza de cero. Se mide desde el último mensaje (no desde el primero)
      para que una conversación activa no pierda su principio a mitad.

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
        messages = self._messages.get(user_id, [])
        # Restamos en UTC: con la misma zona horaria, Python resta la hora del reloj
        # e ignora el cambio de horario de verano (el hueco saldría 1 h mal esa noche).
        if messages and now.astimezone(UTC) - messages[-1].at.astimezone(UTC) > self._idle:
            del self._messages[user_id]
            logger.info("Historial reiniciado por inactividad")
            return []
        return list(messages)

    async def add_messages(self, user_id: str, messages: list[ChatMessage]) -> None:
        stored = self._messages.setdefault(user_id, [])
        stored.extend(messages)
        # Descartamos los más viejos: el almacén nunca guarda más del tope.
        del stored[: -self._max_messages]

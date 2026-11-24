import logging
from datetime import UTC, datetime, timedelta

from app.domain.conversation import ChatMessage, Role

logger = logging.getLogger(__name__)


class InMemoryConversationStore:
    """Historial reciente de cada usuaria (memoria a corto plazo).

    Dos reglas para que el historial no crezca ni arrastre temas viejos:
    - Tope: solo se guardan los `max_messages` últimos mensajes.
    - Inactividad: si el ÚLTIMO mensaje tiene más de `idle`, la conversación
      empieza de cero. Se mide desde el último mensaje (no desde el primero)
      para que una conversación activa no pierda su principio a mitad.

    ⚠️ Temporal (Hito 5): si se reinicia el servidor, el historial se pierde.
    En la Fase 4 se sustituirá por un almacén con PostgreSQL con estos mismos métodos.
    """

    def __init__(self, max_messages: int, idle: timedelta) -> None:
        self._max_messages = max_messages
        self._idle = idle
        self._messages: dict[str, list[ChatMessage]] = {}

    @property
    def max_messages(self) -> int:
        return self._max_messages

    def recent(self, user_id: str, now: datetime) -> list[ChatMessage]:
        """Mensajes recientes en orden cronológico (una copia)."""
        messages = self._messages.get(user_id, [])
        # Restamos en UTC: con la misma zona horaria, Python resta la hora del reloj
        # e ignora el cambio de horario de verano (el hueco saldría 1 h mal esa noche).
        if messages and now.astimezone(UTC) - messages[-1].at.astimezone(UTC) > self._idle:
            del self._messages[user_id]
            logger.info("Historial reiniciado por inactividad")
            return []
        return list(messages)

    def add(self, user_id: str, role: Role, text: str, at: datetime) -> None:
        messages = self._messages.setdefault(user_id, [])
        messages.append(ChatMessage(role=role, text=text, at=at))
        # Descartamos los más viejos: el almacén nunca guarda más del tope.
        del messages[: -self._max_messages]

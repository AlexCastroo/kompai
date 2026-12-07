from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

# Quién habla: la usuaria ("user") o Kompai ("assistant").
# Son los mismos nombres que usa la API de OpenAI para los mensajes.
Role = Literal["user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    """Un mensaje de la conversación: solo el texto, sin herramientas ni razonamiento."""

    role: Role
    text: str
    at: datetime  # con zona horaria: se compara con "ahora" para la regla de inactividad


class ConversationStore(Protocol):
    """Lo que el agente necesita del historial (memoria a corto plazo).

    Dos implementaciones: InMemoryConversationStore (tests y scripts) y
    PostgresConversationStore (la app).
    """

    @property
    def max_messages(self) -> int: ...

    async def recent(self, user_id: str, now: datetime) -> list[ChatMessage]:
        """Los últimos mensajes en orden cronológico; [] si hubo un silencio largo."""
        ...

    async def add_messages(self, user_id: str, messages: list[ChatMessage]) -> None:
        """Guarda los mensajes TODOS o NINGUNO (el historial nunca queda a medias)."""
        ...

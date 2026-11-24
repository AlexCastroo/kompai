from dataclasses import dataclass
from datetime import datetime
from typing import Literal

# Quién habla: la usuaria ("user") o Kompai ("assistant").
# Son los mismos nombres que usa la API de OpenAI para los mensajes.
Role = Literal["user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    """Un mensaje de la conversación: solo el texto, sin herramientas ni razonamiento."""

    role: Role
    text: str
    at: datetime  # con zona horaria: se compara con "ahora" para la regla de inactividad

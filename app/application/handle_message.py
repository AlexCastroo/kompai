import logging
from dataclasses import dataclass
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IncomingMessage:
    """Mensaje entrante, independiente del formato del webhook de Meta."""

    message_id: str
    sender: str  # número de teléfono en formato internacional sin "+"
    type: str  # "text", "audio", "image"...
    text: str | None = None


class MessageSender(Protocol):
    """Lo único que este caso de uso necesita saber del canal de salida."""

    async def send_text(self, to: str, body: str) -> None: ...


async def handle_message(message: IncomingMessage, sender: MessageSender) -> None:
    """Decide qué responder a un mensaje entrante.

    Hito 2: eco. En el Hito 3 aquí se llamará al modelo de OpenAI.
    """
    if message.type == "text" and message.text:
        reply = f"Eco: {message.text}"
    else:
        reply = "Por ahora solo entiendo mensajes de texto."

    try:
        await sender.send_text(to=message.sender, body=reply)
    except Exception:
        # Se ejecuta en segundo plano: si falla, no hay nadie a quien devolver
        # el error, así que lo registramos con su traza.
        logger.exception("No se pudo responder al mensaje %s", message.message_id)

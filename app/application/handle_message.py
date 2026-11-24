import logging
from dataclasses import dataclass
from typing import Protocol

from app.application.user_locks import UserLocks

logger = logging.getLogger(__name__)

NON_TEXT_MESSAGE = "Por ahora solo entiendo mensajes de texto."
APOLOGY_MESSAGE = "Lo siento, ahora mismo no puedo responder. Inténtalo en un rato."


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


class Responder(Protocol):
    """Lo único que este caso de uso necesita saber de la IA.

    user_id: quién escribe (las herramientas solo tocan SUS datos).
    """

    async def reply(self, user_id: str, text: str) -> str: ...


async def handle_message(
    message: IncomingMessage, sender: MessageSender, responder: Responder, locks: UserLocks
) -> None:
    """Decide qué responder a un mensaje entrante y lo envía."""
    # Un mensaje de cada vez por usuaria: pensar Y enviar van dentro del candado,
    # así el historial se guarda en orden y las respuestas salen en orden.
    # "async with" libera el candado aunque algo falle dentro.
    async with locks.for_user(message.sender):
        if message.type == "text" and message.text:
            try:
                reply = await responder.reply(message.sender, message.text)
            except Exception:
                # La usuaria nunca se queda sin respuesta; el detalle va al log.
                logger.exception("La IA falló al procesar el mensaje %s", message.message_id)
                reply = APOLOGY_MESSAGE
        else:
            reply = NON_TEXT_MESSAGE

        try:
            await sender.send_text(to=message.sender, body=reply)
        except Exception:
            # Se ejecuta en segundo plano: si falla, no hay nadie a quien devolver
            # el error, así que lo registramos con su traza.
            logger.exception("No se pudo responder al mensaje %s", message.message_id)

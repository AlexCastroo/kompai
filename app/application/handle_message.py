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

    async def remember(self, user_id: str, text: str, answer: str) -> None:
        """Guarda el intercambio en el historial (solo si la respuesta llegó)."""
        ...


async def handle_message(
    message: IncomingMessage, sender: MessageSender, responder: Responder, locks: UserLocks
) -> None:
    """Decide qué responder a un mensaje entrante y lo envía."""
    # Un mensaje de cada vez por usuaria: pensar Y enviar van dentro del candado,
    # así el historial se guarda en orden y las respuestas salen en orden.
    # "async with" libera el candado aunque algo falle dentro.
    async with locks.for_user(message.sender):
        ai_answered = False  # solo las respuestas de la IA van al historial
        if message.type == "text" and message.text:
            try:
                reply = await responder.reply(message.sender, message.text)
                ai_answered = True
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
            return  # no llegó: no se guarda en el historial

        # Llegó (Meta lo aceptó): ahora sí forma parte de la conversación.
        # Ni las disculpas ni los avisos de "solo texto" se guardan.
        if ai_answered:
            try:
                await responder.remember(message.sender, message.text, reply)
            except Exception:
                # La usuaria ya tiene su respuesta: solo se pierde este intercambio
                # del historial. Se registra sin contenido (datos personales).
                logger.exception("No se pudo guardar el historial del mensaje %s", message.message_id)

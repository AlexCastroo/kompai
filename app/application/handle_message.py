import logging
from dataclasses import dataclass
from typing import Protocol

from app.application.user_locks import UserLocks
from app.domain.voice import AudioTooLong

logger = logging.getLogger(__name__)

NON_TEXT_MESSAGE = "Por ahora solo entiendo mensajes de texto."
APOLOGY_MESSAGE = "Lo siento, ahora mismo no puedo responder. Inténtalo en un rato."
AUDIO_ERROR_MESSAGE = "No he podido entender el audio. ¿Me lo escribes o lo grabas otra vez?"
AUDIO_TOO_LONG_MESSAGE = "El audio es demasiado largo (máximo 5 minutos). ¿Me lo mandas en varios más cortos?"


@dataclass(frozen=True)
class IncomingMessage:
    """Mensaje entrante, independiente del formato del webhook de Meta."""

    message_id: str
    sender: str  # número de teléfono en formato internacional sin "+" (a quién se responde)
    account: str  # cuenta dueña de los datos (Hito 11): sus móviles comparten datos y conversación
    type: str  # "text", "audio", "image"...
    text: str | None = None
    media_id: str | None = None  # notas de voz: id del audio en WhatsApp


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


WHATSAPP_MAX_CHARS = 4096  # límite de WhatsApp para un mensaje de texto
MAX_ECHO_CHARS = 1000  # lo entendido de un audio largo se recorta; la respuesta va entera


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class Listener(Protocol):
    """Pasa una nota de voz a texto (Hito 12).

    account: la cuenta que habla; sus nombres (empleadas, edificios) ayudan a transcribir.
    """

    async def transcribe(self, media_id: str, account: str) -> str: ...


async def handle_message(
    message: IncomingMessage,
    sender: MessageSender,
    responder: Responder,
    locks: UserLocks,
    listener: Listener | None = None,
) -> None:
    """Decide qué responder a un mensaje entrante y lo envía."""
    # Un mensaje de cada vez por usuaria: pensar Y enviar van dentro del candado,
    # así el historial se guarda en orden y las respuestas salen en orden.
    # "async with" libera el candado aunque algo falle dentro.
    # Candado por CUENTA: dos móviles de la misma persona se atienden de uno en uno.
    async with locks.for_user(message.account):
        ai_answered = False  # solo las respuestas de la IA van al historial
        text, heard, reply = None, None, None
        if message.type == "text":
            text = message.text
        elif message.type == "audio" and message.media_id and listener:
            # Nota de voz: primero a texto; después, igual que un mensaje escrito.
            try:
                heard = text = await listener.transcribe(message.media_id, message.account)
            except AudioTooLong:
                reply = AUDIO_TOO_LONG_MESSAGE
            except Exception:
                logger.exception("No se pudo transcribir el audio %s", message.message_id)
                reply = AUDIO_ERROR_MESSAGE

        if reply is None:
            if text:
                try:
                    reply = await responder.reply(message.account, text)
                    ai_answered = True
                except Exception:
                    # La usuaria nunca se queda sin respuesta; el detalle va al log.
                    logger.exception("La IA falló al procesar el mensaje %s", message.message_id)
                    reply = APOLOGY_MESSAGE
            else:
                reply = NON_TEXT_MESSAGE

        # Lo entendido del audio va delante: como los cuadrantes se guardan sin
        # confirmar, así un error de transcripción se ve al momento.
        body = f"🎤 «{_shorten(heard, MAX_ECHO_CHARS)}»\n\n{reply}" if heard else reply
        # WhatsApp rechaza textos más largos: la usuaria se quedaría sin respuesta.
        body = _shorten(body, WHATSAPP_MAX_CHARS)

        try:
            await sender.send_text(to=message.sender, body=body)
        except Exception:
            # Se ejecuta en segundo plano: si falla, no hay nadie a quien devolver
            # el error, así que lo registramos con su traza.
            logger.exception("No se pudo responder al mensaje %s", message.message_id)
            return  # no llegó: no se guarda en el historial

        # Llegó (Meta lo aceptó): ahora sí forma parte de la conversación.
        # Ni las disculpas ni los avisos de "solo texto" se guardan.
        if ai_answered:
            try:
                await responder.remember(message.account, text, reply)
            except Exception:
                # La usuaria ya tiene su respuesta: solo se pierde este intercambio
                # del historial. Se registra sin contenido (datos personales).
                logger.exception("No se pudo guardar el historial del mensaje %s", message.message_id)

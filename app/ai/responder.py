import logging
import time
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

logger = logging.getLogger(__name__)

# Nombres en español escritos a mano: no dependemos del "locale" del sistema,
# que cambia entre Windows, Linux y Docker.
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

SYSTEM_PROMPT = """\
Eres Kompai, un asistente personal que ayuda a organizar la vida cotidiana.
Hablas en español, con un tono cercano y amable, y tuteas.
Respondes de forma breve y clara, como en un chat de WhatsApp (sin títulos ni tablas).
Hoy es {date}, hora {time} ({timezone}).
Si no sabes algo, lo dices; no inventas datos.
Todavía NO puedes guardar tareas, recordatorios ni datos, NO recuerdas \
conversaciones anteriores y NO puedes enviar avisos más tarde.
Nunca digas ni insinúes que has apuntado, guardado o que recordarás algo.
Si te lo piden, di claramente que aún no sabes hacerlo y sugiere que lo \
apunten en su agenda o en una alarma del móvil."""


class EmptyResponseError(Exception):
    """El modelo no devolvió texto (p. ej. el razonamiento agotó los tokens)."""


def format_spanish_date(moment: datetime) -> str:
    return f"{DAYS[moment.weekday()]} {moment.day} de {MONTHS[moment.month - 1]} de {moment.year}"


def build_instructions(moment: datetime) -> str:
    """System prompt con la fecha y la hora actuales: el modelo no sabe qué día es."""
    return SYSTEM_PROMPT.format(
        date=format_spanish_date(moment),
        time=moment.strftime("%H:%M"),
        timezone=str(moment.tzinfo),
    )


class OpenAIResponder:
    """Genera la respuesta a un mensaje usando la Responses API de OpenAI.

    Cada llamada es independiente: el modelo no recuerda mensajes anteriores.
    """

    def __init__(
        self,
        client: AsyncOpenAI,
        model: str,
        timezone: str,
        max_output_tokens: int,
        reasoning_effort: str,
        now: Callable[[ZoneInfo], datetime] = datetime.now,
    ):
        self._client = client
        self._model = model
        self._tz = ZoneInfo(timezone)
        self._max_output_tokens = max_output_tokens
        self._reasoning_effort = reasoning_effort
        # Inyectable para que los tests usen una fecha fija.
        self._now = now

    async def reply(self, text: str) -> str:
        started = time.perf_counter()
        response = await self._client.responses.create(
            model=self._model,
            instructions=build_instructions(self._now(self._tz)),
            input=text,
            max_output_tokens=self._max_output_tokens,
            reasoning={"effort": self._reasoning_effort},
            # Por defecto OpenAI guarda las respuestas en su plataforma.
            # No lo necesitamos (la memoria será nuestra) y así hay menos datos personales fuera.
            store=False,
        )
        elapsed = time.perf_counter() - started

        # Registramos coste y rendimiento, NUNCA el contenido.
        usage = response.usage
        logger.info(
            "OpenAI model=%s status=%s tokens_in=%s tokens_out=%s time=%.1fs",
            self._model,
            response.status,
            usage.input_tokens if usage else "?",
            usage.output_tokens if usage else "?",
            elapsed,
        )

        answer = (response.output_text or "").strip()
        if not answer:
            raise EmptyResponseError(f"Respuesta vacía (status={response.status})")
        return answer

"""El agent loop: preguntar al modelo → ejecutar lo que pide → devolverle el resultado.

Ver docs/conceptos/agent-loop-y-herramientas.md
"""

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from app.ai.prompts import MAX_TASKS_IN_CONTEXT, build_instructions
from app.ai.cleaning_tools import CLEANING_TOOL_DEFINITIONS
from app.ai.cuadrante_tools import CUADRANTE_TOOL_DEFINITIONS, CuadranteAccess
from app.ai.drive_tools import DRIVE_TOOL_DEFINITIONS, DriveAccess
from app.ai.tools import TOOL_DEFINITIONS, execute_tool
from app.domain.conversation import ChatMessage, ConversationStore
from app.domain.tasks import TaskStore
from app.infrastructure.cleaning_store import PostgresCleaningStore

logger = logging.getLogger(__name__)


class EmptyResponseError(Exception):
    """El modelo no devolvió texto (p. ej. el razonamiento agotó los tokens)."""


class TooManyTurnsError(Exception):
    """El modelo siguió pidiendo herramientas más allá del límite de vueltas."""


@dataclass(frozen=True)
class AccountTools:
    """Lo que solo tienen las cuentas con Google Drive (Hito 11): su Drive y su PDF."""

    drive: DriveAccess | None = None
    cuadrante: CuadranteAccess | None = None


class Agent:
    """Asistente con herramientas y con memoria a corto plazo.

    En cada reply() se envían los mensajes recientes de la conversación
    (solo texto). El nuevo intercambio se guarda con remember(), cuando
    la respuesta ha llegado de verdad a la usuaria.
    """

    def __init__(
        self,
        client: AsyncOpenAI,
        store: TaskStore,
        conversations: ConversationStore,
        model: str,
        timezone: str,
        max_output_tokens: int,
        reasoning_effort: str,
        # 8: una asignación completa de cuadrantes (alta de empleada y de edificio,
        # cuota, limpiezas y consulta) son 5 vueltas con herramientas + la respuesta.
        max_turns: int = 8,
        now: Callable[[ZoneInfo], datetime] = datetime.now,
        cleanings: PostgresCleaningStore | None = None,
        # Drive y PDF de cada cuenta (Hito 11): cada persona, su propio Drive.
        tools_for: Callable[[str], "AccountTools"] | None = None,
    ):
        self._client = client
        self._store = store
        self._conversations = conversations
        self._model = model
        self._tz = ZoneInfo(timezone)
        self._max_output_tokens = max_output_tokens
        self._reasoning_effort = reasoning_effort
        self._max_turns = max_turns
        self._now = now  # inyectable para que los tests usen una fecha fija
        # Cuadrantes (Hito 14): sin almacén, ni herramientas ni reglas de cuadrantes
        # (los scripts y tests de tareas siguen igual y no pagan esos tokens).
        self._cleanings = cleanings
        # Drive (Hito 15) y PDF (Hito 16): solo si ESA cuenta tiene Drive.
        self._tools_for = tools_for or (lambda account: AccountTools())

    def _tools(self, extra: "AccountTools") -> list[dict]:
        return (
            TOOL_DEFINITIONS
            + (CLEANING_TOOL_DEFINITIONS if self._cleanings else [])
            + (DRIVE_TOOL_DEFINITIONS if extra.drive else [])
            + (CUADRANTE_TOOL_DEFINITIONS if extra.cuadrante else [])
        )

    async def reply(self, user_id: str, text: str) -> str:
        now = self._now(self._tz)  # una sola vez: instrucciones, historial y al guardar
        extra = self._tools_for(user_id)  # Drive y PDF de esta cuenta (o ninguno)
        tools = self._tools(extra)

        # Memoria a corto plazo: los mensajes recientes (solo texto), ya recortados
        # por el almacén (tope de mensajes y reinicio por inactividad).
        history = await self._conversations.recent(user_id, now)
        # Medimos sin registrar contenido: ¿cuánto historial entra y se llega al tope?
        logger.info(
            "Historial mensajes=%d tope=%s",
            len(history),
            "sí" if len(history) >= self._conversations.max_messages else "no",
        )

        # "input" = historial + mensaje nuevo. En cada vuelta crece con lo que pidió
        # el modelo y los resultados de las herramientas (eso NO se guarda después).
        conversation: list[dict] = [{"role": m.role, "content": m.text} for m in history]
        conversation.append({"role": "user", "content": text})

        for turn in range(1, self._max_turns + 1):
            # Tareas pendientes en el contexto (Hito 9): se leen de la base en CADA
            # vuelta, así lo creado o cambiado en la vuelta anterior ya aparece.
            # El modelo se ahorra pedir get_tasks (una vuelta entera menos).
            pending = await self._store.list(user_id)
            if turn == 1:
                # Solo el número, nunca el contenido (datos personales).
                logger.info("Tareas en contexto=%d", min(len(pending), MAX_TASKS_IN_CONTEXT))
            instructions = build_instructions(
                now, pending, with_cleanings=self._cleanings is not None, with_drive=extra.drive is not None,
                with_cuadrante=extra.cuadrante is not None,
            )

            started = time.perf_counter()
            response = await self._client.responses.create(
                model=self._model,
                instructions=instructions,
                input=conversation,
                tools=tools,
                max_output_tokens=self._max_output_tokens,
                reasoning={"effort": self._reasoning_effort},
                # store=False: OpenAI no guarda nada, así que no "recuerda" la vuelta
                # anterior. Nosotros le reenviamos todo, incluido su razonamiento
                # (cifrado: no podemos leerlo, pero el modelo sí).
                store=False,
                include=["reasoning.encrypted_content"],
            )
            elapsed = time.perf_counter() - started

            tool_calls = [item for item in response.output if item.type == "function_call"]
            usage = response.usage
            logger.info(
                "Agente vuelta=%d model=%s status=%s tokens_in=%s tokens_out=%s time=%.1fs tools=%s",
                turn,
                self._model,
                response.status,
                usage.input_tokens if usage else "?",
                usage.output_tokens if usage else "?",
                elapsed,
                [c.name for c in tool_calls] or "-",
            )

            # Sin herramientas pedidas → es la respuesta final.
            if not tool_calls:
                answer = (response.output_text or "").strip()
                if not answer:
                    raise EmptyResponseError(f"Respuesta vacía (status={response.status})")
                # El historial NO se guarda aquí: handle_message llama a remember()
                # cuando WhatsApp ha aceptado el envío (si no, no llegó a la usuaria).
                return answer

            # 1. Reenviamos TODO lo que generó el modelo en esta vuelta
            #    (razonamiento + peticiones de herramientas).
            conversation += [
                item.model_dump(by_alias=True, exclude_none=True) for item in response.output
            ]
            # 2. Ejecutamos cada herramienta y añadimos su resultado, unido por call_id.
            for call in tool_calls:
                result = await execute_tool(
                    call.name, call.arguments, user_id, self._store,
                    cleanings=self._cleanings, drive=extra.drive, cuadrante=extra.cuadrante,
                )
                # Registramos si fue bien, NUNCA los argumentos (contienen datos personales).
                logger.info("Herramienta %s ok=%s", call.name, result.get("ok"))
                conversation.append(
                    {
                        "type": "function_call_output",
                        "call_id": call.call_id,
                        "output": json.dumps(result, ensure_ascii=False),
                    }
                )

        raise TooManyTurnsError(f"Más de {self._max_turns} vueltas sin respuesta final")

    async def remember(self, user_id: str, text: str, answer: str) -> None:
        """Guarda el intercambio en el historial. Se llama solo si la respuesta llegó.

        Los dos en una sola operación (todos o ninguno), para que el historial
        nunca quede con una pregunta sin respuesta. Misma hora para los dos: el
        almacén conserva el orden en que se guardan.
        """
        now = self._now(self._tz)
        await self._conversations.add_messages(
            user_id, [ChatMessage("user", text, now), ChatMessage("assistant", answer, now)]
        )

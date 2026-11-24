"""El agent loop: preguntar al modelo → ejecutar lo que pide → devolverle el resultado.

Ver docs/conceptos/agent-loop-y-herramientas.md
"""

import json
import logging
import time
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from app.ai.prompts import build_instructions
from app.ai.tools import TOOL_DEFINITIONS, execute_tool
from app.infrastructure.task_store import InMemoryTaskStore

logger = logging.getLogger(__name__)


class EmptyResponseError(Exception):
    """El modelo no devolvió texto (p. ej. el razonamiento agotó los tokens)."""


class TooManyTurnsError(Exception):
    """El modelo siguió pidiendo herramientas más allá del límite de vueltas."""


class Agent:
    """Asistente con herramientas. Cada llamada a reply() es independiente:
    todavía no hay historial de conversación (Hito 5)."""

    def __init__(
        self,
        client: AsyncOpenAI,
        store: InMemoryTaskStore,
        model: str,
        timezone: str,
        max_output_tokens: int,
        reasoning_effort: str,
        max_turns: int = 5,
        now: Callable[[ZoneInfo], datetime] = datetime.now,
    ):
        self._client = client
        self._store = store
        self._model = model
        self._tz = ZoneInfo(timezone)
        self._max_output_tokens = max_output_tokens
        self._reasoning_effort = reasoning_effort
        self._max_turns = max_turns
        self._now = now  # inyectable para que los tests usen una fecha fija

    async def reply(self, user_id: str, text: str) -> str:
        instructions = build_instructions(self._now(self._tz))
        # "input" es la conversación de ESTA petición. Empieza con el mensaje de la
        # usuaria y en cada vuelta crece con lo que pidió el modelo y los resultados.
        conversation: list[dict] = [{"role": "user", "content": text}]

        for turn in range(1, self._max_turns + 1):
            started = time.perf_counter()
            response = await self._client.responses.create(
                model=self._model,
                instructions=instructions,
                input=conversation,
                tools=TOOL_DEFINITIONS,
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
                return answer

            # 1. Reenviamos TODO lo que generó el modelo en esta vuelta
            #    (razonamiento + peticiones de herramientas).
            conversation += [
                item.model_dump(by_alias=True, exclude_none=True) for item in response.output
            ]
            # 2. Ejecutamos cada herramienta y añadimos su resultado, unido por call_id.
            for call in tool_calls:
                result = execute_tool(call.name, call.arguments, user_id, self._store)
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

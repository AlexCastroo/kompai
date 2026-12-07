"""Laboratorio de tokens: qué se envía a OpenAI en cada vuelta y cuánto cuesta.

Ejecuta una conversación preparada contra OpenAI REAL con el mismo Agent que el
servidor, y muestra por cada vuelta:
  - tokens de entrada/salida y herramientas pedidas (lo que se paga);
  - el desglose de la entrada: instrucciones, herramientas, historial, mensaje
    y "esta petición" (razonamiento + function_call + resultados de vueltas previas);
  - qué elementos viajan en "input".

El desglose se calcula con responses.input_tokens.count, que cuenta tokens SIN
generar respuesta (gratis): se cuentan variantes de la petición y se restan.

No cambia nada de la app: envuelve el cliente de OpenAI y apunta lo que pasa.

Uso:
    uv run python -m scripts.token_lab --flujo largo      # 16 mensajes (supera el tope de 10)
    uv run python -m scripts.token_lab --flujo editar     # 6 mensajes editando una tarea
    uv run python -m scripts.token_lab --flujo editar --detalle   # + JSON de cada petición

El resultado también se guarda en logs/token_lab-<flujo>-<fecha>.txt
"""

import argparse
import asyncio
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI

from app.ai.agent import Agent
from app.config import get_settings
from app.infrastructure.conversation_store import InMemoryConversationStore
from app.infrastructure.task_store import InMemoryTaskStore

LOCAL_USER = "token_lab"

FLOWS = {
    "largo": [
        "Hola Kompai, ¿qué tal?",
        "Mañana a las 12 tengo que ir a la cooperativa a llevar 4 garrafas de lejía",
        "¿y a qué hora era?",
        "Apúntame también comprar pan",
        "El viernes tengo dentista a las 17:30",
        "¿Qué tengo mañana?",
        "¿Cuántas garrafas tenía que llevar?",
        "Ya compré el pan",
        "Gracias, eres un sol",
        "El sábado quiero limpiar el baño y la cocina",
        "¿Qué tengo el fin de semana?",
        "Lo del dentista al final es a las 18:00",
        "¿Me quedan muchas cosas pendientes?",
        "Ya fui a la cooperativa",
        "¿Qué día era lo del dentista?",
        "Vale, nada más por hoy. ¡Hasta mañana!",
    ],
    "editar": [
        "Apúntame ir al médico",
        "el jueves a las 10",
        "mejor a las 11",
        "cámbiale el nombre a 'Revisión con la doctora Pérez'",
        "ya fui",
        "¿qué me queda pendiente?",
    ],
}


class Report:
    """Imprime en pantalla y guarda lo mismo en un fichero."""

    def __init__(self, path: Path):
        path.parent.mkdir(exist_ok=True)
        self.path = path
        self._file = path.open("w", encoding="utf-8")

    def __call__(self, line: str = "") -> None:
        print(line)
        self._file.write(line + "\n")

    def close(self) -> None:
        self._file.close()


class RecordingResponses:
    """Se hace pasar por client.responses: deja pasar cada llamada y la apunta."""

    def __init__(self, real):
        self._real = real
        self.turns: list[dict] = []  # una entrada por vuelta del agente

    async def create(self, **kwargs):
        sent = {**kwargs, "input": list(kwargs["input"])}  # copia: el agente sigue añadiendo
        response = await self._real.create(**kwargs)
        self.turns.append({"request": sent, "response": response})
        return response


class RecordingClient:
    def __init__(self, real: AsyncOpenAI):
        self.responses = RecordingResponses(real.responses)


def describe(item: dict) -> str:
    """Una línea corta por elemento de "input"."""
    if "role" in item and isinstance(item.get("content"), str):
        text = item["content"].replace("\n", " ")
        return f"[{item['role']}] {text[:32]}{'…' if len(text) > 32 else ''}"
    kind = item.get("type")
    if kind == "reasoning":
        return "[razonamiento cifrado]"
    if kind == "function_call":
        return f"[function_call {item.get('name')}]"
    if kind == "function_call_output":
        return "[resultado de herramienta]"
    return f"[{kind}]"


def for_display(request: dict) -> dict:
    """La petición tal cual, pero acortando lo ilegible (razonamiento cifrado)."""
    shown = dict(request)
    shown["input"] = [
        {**i, "encrypted_content": i["encrypted_content"][:30] + "…"}
        if isinstance(i, dict) and i.get("encrypted_content")
        else i
        for i in request["input"]
    ]
    shown["tools"] = [t["name"] for t in request.get("tools", [])]
    shown["instructions"] = request["instructions"][:80] + "…"
    return shown


async def count(client: AsyncOpenAI, model: str, **parts) -> int | None:
    """Tokens de entrada de una petición, sin generar respuesta (gratis)."""
    try:
        result = await client.responses.input_tokens.count(model=model, **parts)
        return result.input_tokens
    except Exception as exc:  # si OpenAI no acepta alguna variante, no rompemos el informe
        logging.getLogger(__name__).warning("No se pudo contar: %s", exc)
        return None


def cached_tokens(usage) -> int:
    """Tokens de entrada que OpenAI sirvió de su caché (se cobran más baratos)."""
    details = getattr(usage, "input_tokens_details", None)
    return getattr(details, "cached_tokens", 0) or 0


def diff(a: int | None, b: int | None) -> str:
    return "?" if a is None or b is None else f"{a - b}"


async def breakdown(client: AsyncOpenAI, model: str, first: dict) -> dict:
    """Peso de cada parte, a partir de la petición de la vuelta 1 (historial + mensaje)."""
    instructions, tools = first["instructions"], first["tools"]
    *history, message = first["input"]
    only_msg = await count(client, model, input=[message])
    hist_msg = await count(client, model, input=history + [message])
    instr_msg = await count(client, model, instructions=instructions, input=[message])
    base = await count(client, model, instructions=instructions, input=first["input"], tools=tools)
    instr_hist_msg = await count(client, model, instructions=instructions, input=first["input"])
    return {
        "instrucciones": diff(instr_msg, only_msg),
        "herramientas": diff(base, instr_hist_msg),
        "historial": diff(hist_msg, only_msg),
        "mensaje": "?" if only_msg is None else str(only_msg),
        "base": base,
    }


async def main(flow: str, detail: bool) -> None:
    settings = get_settings()
    tz = ZoneInfo(settings.timezone)
    stamp = datetime.now(tz).strftime("%Y%m%d-%H%M")
    out = Report(Path("logs") / f"token_lab-{flow}-{stamp}.txt")
    messages = FLOWS[flow]

    store = InMemoryTaskStore()
    conversations = InMemoryConversationStore(
        max_messages=settings.history_max_messages,
        idle=timedelta(hours=settings.history_idle_hours),
    )
    summary = []
    async with AsyncOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        timeout=settings.openai_timeout_seconds,
        max_retries=2,
    ) as real_client:
        recorder = RecordingClient(real_client)
        agent = Agent(
            client=recorder,
            store=store,
            conversations=conversations,
            model=settings.openai_model,
            timezone=settings.timezone,
            max_output_tokens=settings.openai_max_output_tokens,
            reasoning_effort=settings.openai_reasoning_effort,
        )
        model = settings.openai_model
        out(f"TOKEN LAB · flujo '{flow}' · {len(messages)} mensajes · modelo {model}")
        out(f"Historial: máx. {settings.history_max_messages} mensajes · reinicio tras {settings.history_idle_hours} h")

        for n, text in enumerate(messages, start=1):
            history_before = len(await conversations.recent(LOCAL_USER, datetime.now(tz)))
            start = len(recorder.responses.turns)
            answer = await agent.reply(LOCAL_USER, text)
            await agent.remember(LOCAL_USER, text, answer)  # como handle_message tras enviar
            turns = recorder.responses.turns[start:]

            out()
            top = " (tope)" if history_before >= settings.history_max_messages else ""
            out(f"── Mensaje {n}/{len(messages)}: \"{text}\"   historial={history_before}{top}")
            parts = await breakdown(real_client, model, turns[0]["request"])
            for v, turn in enumerate(turns, start=1):
                request, response = turn["request"], turn["response"]
                usage = response.usage
                tools = [i.name for i in response.output if i.type == "function_call"] or "-"
                cached = cached_tokens(usage)
                out(f"   vuelta {v}  in={usage.input_tokens}  (en caché {cached})  out={usage.output_tokens}  tools={tools}")
                if v == 1:
                    out(
                        f"             instrucciones {parts['instrucciones']} · herramientas {parts['herramientas']}"
                        f" · historial {parts['historial']} · mensaje {parts['mensaje']}"
                    )
                else:
                    full = await count(
                        real_client, model, instructions=request["instructions"],
                        input=request["input"], tools=request["tools"],
                    )
                    out(f"             + esta petición (vueltas anteriores y resultados) {diff(full, parts['base'])}")
                out("             enviado: " + " · ".join(describe(i) for i in request["input"]))
                if detail:
                    out(json.dumps(for_display(request), ensure_ascii=False, indent=2, default=str))
            out(f"   KOMPAI: {answer}")
            summary.append((n, text, len(turns), sum(t["response"].usage.input_tokens for t in turns),
                            sum(t["response"].usage.output_tokens for t in turns), history_before,
                            sum(cached_tokens(t["response"].usage) for t in turns)))

    out()
    out("── RESUMEN " + "─" * 60)
    out(f"{'#':>3}  {'mensaje':<34} {'vueltas':>7} {'in total':>9} {'caché':>6} {'out':>5} {'historial':>9}")
    for n, text, turns, tin, tout, hist, cached in summary:
        short = text[:33] + ("…" if len(text) > 33 else "")
        out(f"{n:>3}  {short:<34} {turns:>7} {tin:>9} {cached:>6} {tout:>5} {hist:>9}")
    total_in = sum(s[3] for s in summary)
    total_out = sum(s[4] for s in summary)
    total_cached = sum(s[6] for s in summary)
    out(f"     {'TOTAL':<34} {sum(s[2] for s in summary):>7} {total_in:>9} {total_cached:>6} {total_out:>5}")
    out(f"     Media por mensaje: {total_in // len(summary)} in · {total_out // len(summary)} out")
    out()
    out("Tareas al final:")
    for t in await store.list(LOCAL_USER, include_done=True):
        when = " ".join(filter(None, [str(t.due_date or ""), str(t.due_time or "")[:5]]))
        out(f"  [{'x' if t.done else ' '}] #{t.id} {t.title}" + (f" ({when})" if when else ""))
    out()
    out(f"Guardado en {out.path}")
    out.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Mide qué se envía a OpenAI y cuánto cuesta.")
    parser.add_argument("--flujo", choices=sorted(FLOWS), default="editar")
    parser.add_argument("--detalle", action="store_true", help="Imprimir el JSON de cada petición")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="LOG: %(message)s")
    asyncio.run(main(args.flujo, args.detalle))

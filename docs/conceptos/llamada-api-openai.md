# Cómo hace Kompai una llamada a OpenAI

## Qué es

Cuando llega un mensaje de texto, Kompai envía a OpenAI las **instrucciones** (quién es Kompai y qué fecha es) junto con el **mensaje de la usuaria**, y recibe el texto generado.
Todo ocurre en `app/ai/responder.py`.

```
webhook  →  handle_message  →  responder.reply("Hola")  →  OpenAI (Responses API)
```

## 1. El cliente se crea una sola vez, al arrancar (`app/main.py`)

```python
async with (
    httpx.AsyncClient(timeout=10.0) as http,
    AsyncOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        timeout=settings.openai_timeout_seconds,   # 30 s como máximo por llamada
        max_retries=2,                             # reintenta errores temporales
    ) as openai_client,
):
    app.state.openai = openai_client
    yield
```

- `AsyncOpenAI` es el cliente del SDK: guarda la API key y mantiene las conexiones abiertas con `api.openai.com`.
- Se crea **una vez** y lo comparten todas las peticiones (crear uno por mensaje sería más lento).
- `max_retries=2`: si OpenAI devuelve un error temporal (429, 5xx), el SDK espera y reintenta solo.
  Se vio en el log cuando no había saldo: `Retrying request in 0.45 seconds (retry 1 of 2)`.

## 2. Se inyecta en cada mensaje (`app/api/whatsapp_webhook.py`)

```python
def get_responder(request, settings) -> OpenAIResponder:
    return OpenAIResponder(
        client=request.app.state.openai,      # el cliente compartido
        model=settings.openai_model,          # "gpt-5.4-mini"
        timezone=settings.timezone,           # "Europe/Madrid"
        max_output_tokens=settings.openai_max_output_tokens,
        reasoning_effort=settings.openai_reasoning_effort,
    )
```

Toda la configuración sale del `.env`. En los tests, `get_responder` se sustituye por un `FakeResponder` (ver [inyección de dependencias](inyeccion-de-dependencias.md)).

## 3. Las instrucciones, con la fecha (`app/ai/responder.py`)

```python
def build_instructions(moment: datetime) -> str:
    return SYSTEM_PROMPT.format(
        date=format_spanish_date(moment),     # "martes 24 de noviembre de 2026"
        time=moment.strftime("%H:%M"),        # "19:33"
        timezone=str(moment.tzinfo),          # "Europe/Madrid"
    )
```

Se generan **en cada llamada**, porque la hora cambia y el modelo no sabe qué día es.

## 4. La llamada

```python
response = await self._client.responses.create(
    model=self._model,
    instructions=build_instructions(self._now(self._tz)),
    input=text,
    max_output_tokens=self._max_output_tokens,
    reasoning={"effort": self._reasoning_effort},
    store=False,
)
```

| Parámetro | Para qué |
|-----------|----------|
| `model` | Qué modelo responde. Cambiarlo = editar `.env` |
| `instructions` | El *system prompt*: personalidad y reglas. Pesa más que el mensaje de la usuaria |
| `input` | El mensaje de la usuaria. Ahora es solo el último; en la Fase 4 será el historial |
| `max_output_tokens` | Tope de longitud y coste. En `gpt-5.x` **incluye los tokens de razonamiento** |
| `reasoning.effort` | Cuánto "piensa" el modelo antes de responder. `low` = más rápido y más barato |
| `store=False` | Que OpenAI no guarde la respuesta en su plataforma (privacidad) |

`await`: mientras OpenAI piensa (1-5 s), el servidor **no se bloquea** y puede atender otras peticiones.

## 5. Lo que viaja realmente por la red

El SDK solo traduce la llamada a una petición HTTP:

```http
POST https://api.openai.com/v1/responses
Authorization: Bearer sk-proj-...            ← la API key
Content-Type: application/json

{
  "model": "gpt-5.4-mini",
  "instructions": "Eres Kompai, un asistente personal... Hoy es martes 24 de noviembre de 2026, hora 19:33 (Europe/Madrid)...",
  "input": "Hola, ¿qué día es hoy?",
  "max_output_tokens": 1000,
  "reasoning": {"effort": "low"},
  "store": false
}
```

Respuesta de OpenAI (simplificada):

```json
{
  "status": "completed",
  "output": [
    { "type": "reasoning", "summary": [] },
    { "type": "message", "role": "assistant",
      "content": [{ "type": "output_text", "text": "¡Hola! Hoy es martes 24 de noviembre..." }] }
  ],
  "usage": { "input_tokens": 120, "output_tokens": 85 }
}
```

- `output` es una **lista**: primero el razonamiento interno y después el mensaje. En el Hito 4 aparecerán aquí también las **peticiones de herramientas** (`function_call`).
- `response.output_text` es un atajo del SDK que junta los textos del mensaje.
- `usage`: los tokens consumidos, que es lo que se paga.

## 6. Qué hacemos con la respuesta

```python
logger.info("OpenAI model=%s status=%s tokens_in=%s tokens_out=%s time=%.1fs", ...)

answer = (response.output_text or "").strip()
if not answer:
    raise EmptyResponseError(...)
return answer
```

- **Log**: modelo, estado, tokens y tiempo, para controlar coste y velocidad. **Nunca el texto.**
- **Respuesta vacía → error**: si el razonamiento agota los tokens, `status="incomplete"` y no hay texto. Es mejor enviar la disculpa que un mensaje vacío.

## 7. Qué pasa si algo falla (`app/application/handle_message.py`)

```python
try:
    reply = await responder.reply(message.text)
except Exception:
    logger.exception("La IA falló al procesar el mensaje %s", message.message_id)
    reply = APOLOGY_MESSAGE
```

| Error | Quién lo gestiona |
|-------|-------------------|
| Fallo de red, 429 temporal, 5xx | El SDK reintenta 2 veces |
| Sigue fallando / sin saldo / clave inválida / timeout | `handle_message` lo registra → la usuaria recibe la disculpa |
| Respuesta vacía | `EmptyResponseError` → disculpa |

## Errores típicos

- `429 You have no credits remaining`: la cuenta no tiene saldo (pasó al empezar el Hito 3).
- Respuestas vacías con un `max_output_tokens` bajo en modelos de razonamiento.
- Esperar que recuerde el mensaje anterior: cada llamada es independiente (ver [modelos de lenguaje](modelos-de-lenguaje.md)).

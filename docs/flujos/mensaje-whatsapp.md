# Flujo: de tu mensaje a la respuesta en WhatsApp

Estado: **Hito 5** (historial de conversación + candado por usuaria). Se actualizará en cada hito.

Este documento sigue **un mensaje concreto** por todo el sistema, con los datos que viajan en cada paso y el código que lo hace.
Así se ve en el log un mensaje que crea una tarea (Hito 4):

```
INFO app.api.whatsapp_webhook: Mensaje recibido id=wamid.SIMULATED.… type=text
 ▕  127.0.0.1:… - "POST /webhook/whatsapp HTTP/1.1" 200
INFO app.ai.agent: Agente vuelta=1 model=gpt-5.4-mini status=completed tokens_in=… tokens_out=… time=…s tools=['create_task']
INFO app.ai.agent: Herramienta create_task ok=True
INFO app.ai.agent: Agente vuelta=2 model=gpt-5.4-mini status=completed tokens_in=… tokens_out=… time=…s tools=-
```

(En el Hito 3 había una sola línea: `app.ai.responder: OpenAI model=… tokens_in=133 tokens_out=100 time=2.8s`.)

---

## Vista general

```
 ┌──────────┐ ① "Hola, ¿qué      ┌──────────┐ ② POST firmado   ┌───────┐    ┌───────────────────────────────┐
 │  Móvil   │    puedes hacer?"  │ Meta     │ ───────────────► │ ngrok │ ─► │ KOMPAI (tu PC :8000)           │
 │ usuaria  │ ─────────────────► │ (nube)   │ ◄─────────────── │       │ ◄─ │ ③ webhook: firma, parseo       │
 └──────────┘                    └──────────┘ ④ 200 inmediato  └───────┘    │   api/whatsapp_webhook.py      │
      ▲                               ▲                                     └──────────────┬────────────────┘
      │                               │                                                    │ ⑤ segundo plano
      │                               │                                     ┌──────────────▼────────────────┐
      │                               │                                     │ ⑥ handle_message              │
      │                               │                                     │   application/handle_message  │
      │                               │                                     └──────┬───────────────▲────────┘
      │                               │                              ⑦ reply()     │               │ ⑧ texto
      │                               │                                     ┌──────▼───────────────┴────────┐
      │                               │                                     │ Agent (bucle)  ai/agent.py    │ ◄──► OpenAI (1-5 vueltas)
      │                               │                                     │   └─ herramientas ai/tools.py │ ◄──► TaskStore (memoria)
      │                               │                                     └───────────────────────────────┘     (2-5 s)
      │                               │  ⑨ POST /v25.0/{phone_id}/messages  ┌───────────────────────────────┐
      │                               └──────────────────────────────────── │ WhatsAppClient                │
      │        ⑩ entrega              │                                     │ infrastructure/whatsapp_client│
      └───────────────────────────────┘                                     └───────────────────────────────┘
```

**Modo desarrollo:** mientras la app de Meta no está publicada, los pasos ① y ② los sustituye `scripts/simulate_message.py`, que envía el POST directamente a `127.0.0.1:8000` sin pasar por ngrok. **Del paso ③ en adelante, todo es real.**

---

## Paso 0 — Arranque del servidor (una vez)

`uv run fastapi dev` → `app/main.py`

1. `get_settings()` lee el `.env` y valida los tipos. Si falta una variable obligatoria, la app **no arranca**.
2. `lifespan` crea **dos clientes compartidos y el almacén de tareas**, y los guarda en `app.state`:
   - `app.state.http`: un `httpx.AsyncClient` para hablar con Meta.
   - `app.state.openai`: un `AsyncOpenAI`, con un timeout de 30 s y 2 reintentos.
   - `app.state.task_store`: un `InMemoryTaskStore`. **Uno para toda la app**: por eso las tareas sobreviven entre mensajes (pero no al reiniciar).
   - `app.state.conversations`: el historial (`InMemoryConversationStore`, 10 mensajes / 6 h).
   - `app.state.user_locks`: un candado por usuaria (`UserLocks`).
3. Registra las rutas: `/health` y `/webhook/whatsapp`.

En el log aparece `Application startup complete`.
⚠️ **Si cambias el código de forma importante o el `.env`, reinicia el servidor.** Es lo que hizo falta en la primera prueba del Hito 3.

---

## ① y ② — El mensaje entra (Meta o simulador)

**Real:** la usuaria escribe al +1 555 184 6515 → Meta envía un `POST` a la URL del webhook a través de ngrok.
**Simulado:** `uv run python -m scripts.simulate_message 34600000001 "Hola, ¿qué puedes hacer?"`

En ambos casos llega esto:

```http
POST /webhook/whatsapp
Content-Type: application/json
X-Hub-Signature-256: sha256=9f2c...e1          ← HMAC del cuerpo con el App Secret

{
  "object": "whatsapp_business_account",
  "entry": [{ "changes": [{ "field": "messages", "value": {
      "messaging_product": "whatsapp",
      "metadata": { "phone_number_id": "1549..." },
      "messages": [{
          "from": "34600000001",
          "id":   "wamid.SIMULATED.1795548426",
          "timestamp": "1795548426",
          "type": "text",
          "text": { "body": "Hola, ¿qué puedes hacer?" }
      }]
  }}]}]
}
```

---

## ③ — El webhook recibe y valida

`app/api/whatsapp_webhook.py` → `receive()`

| Sub-paso | Qué hace | Si falla |
|----------|----------|----------|
| 3a | Lee el **cuerpo crudo** (bytes) | — |
| 3b | `is_valid_signature()`: recalcula el HMAC con `WHATSAPP_APP_SECRET` y lo compara con la cabecera | **403**, no se hace nada más |
| 3c | `WebhookPayload.model_validate_json()`: Pydantic convierte el JSON en objetos | 200 + log (para que Meta no reintente) |
| 3d | Recorre `entry → changes → messages`. Los avisos de estado (`statuses`) no traen `messages` y se ignoran | — |
| 3e | Traduce a **nuestro formato**: `IncomingMessage(message_id, sender, type, text)` | — |
| 3f | Log: `Mensaje recibido id=... type=text` (**sin el texto**, por privacidad) | — |
| 3g | `background_tasks.add_task(handle_message, incoming, whatsapp, agent)` | — |

FastAPI inyecta `whatsapp` (con `get_whatsapp_client`) y `agent` (con `get_agent`) usando los clientes compartidos y el almacén del paso 0.

---

## ④ — Respuesta inmediata: 200

```
127.0.0.1:65367 - "POST /webhook/whatsapp HTTP/1.1" 200      ← 20:27:06,9xx
```

Kompai responde `{"status": "ok"}` **antes** de pensar la respuesta.
Meta exige una respuesta rápida: si tardáramos los ~3 s de OpenAI, podría reintentar y llegarían respuestas duplicadas.
Ver [tareas en segundo plano](../conceptos/tareas-segundo-plano.md).

---

## ⑤ y ⑥ — En segundo plano: decidir qué responder

`app/application/handle_message.py` → `handle_message()`

```
🔒 candado de esta usuaria (si hay otro mensaje suyo en curso, espera aquí)
¿type == "text" y hay texto?
   ├─ no  → reply = "Por ahora solo entiendo mensajes de texto."
   └─ sí  → reply = await responder.reply(remitente, texto)       ← paso ⑦
              └─ si lanza cualquier error → log + reply = "Lo siento, ahora mismo no puedo responder…"
enviar reply                                                      ← pasos ⑧ y ⑨
¿Meta aceptó el envío y la respuesta era de la IA? → responder.remember(remitente, texto, reply)
🔓 se libera el candado (también si algo falló)
```

El candado hace que dos mensajes seguidos se procesen **uno detrás de otro**: el 2º ve el 1º en su historial y las respuestas salen en orden. Ver [concurrencia y candados](../conceptos/concurrencia-y-candados.md).

`handle_message` **no sabe** que existen OpenAI ni WhatsApp: solo usa `responder.reply()` y `sender.send_text()` (ver [inyección de dependencias](../conceptos/inyeccion-de-dependencias.md)).
El `responder` que recibe es el `Agent`. El remitente se pasa como `user_id`: así las herramientas solo tocan las tareas de quien escribe.

---

## ⑦ — El agent loop

`app/ai/agent.py` → `Agent.reply(user_id, texto)`

Ejemplo: "Mañana a las 12 tengo que ir a la cooperativa".

1. **Construye las instrucciones** con la fecha de Madrid: `build_instructions(ahora)` (`app/ai/prompts.py`).
   **Carga el historial** de esa usuaria (`conversations.recent`): como mucho los 10 últimos mensajes, solo texto; vacío si lleva más de 6 h sin escribir. Log: `Historial mensajes=N tope=sí/no`.
2. **Vuelta 1:** llama a la Responses API con el mensaje **y las definiciones de las herramientas**:

```http
POST https://api.openai.com/v1/responses

{
  "model": "gpt-5.4-mini",
  "instructions": "Eres Kompai... Hoy es martes 24 de noviembre de 2026...",
  "input": [ ...historial (user/assistant)..., { "role": "user", "content": "Mañana a las 12 tengo que ir a la cooperativa" } ],
  "tools": [ create_task, get_tasks, complete_task, update_task ],
  "store": false,
  "include": ["reasoning.encrypted_content"],
  ...
}
```

   El modelo **no responde con texto**, sino que pide una herramienta:

```json
{ "type": "function_call", "name": "create_task", "call_id": "call_abc",
  "arguments": "{\"title\": \"Ir a la cooperativa\", \"due_date\": \"2026-11-25\", \"due_time\": \"12:00\", \"notes\": null}" }
```

3. **Python ejecuta la herramienta** (`app/ai/tools.py` → `execute_tool`): valida los argumentos con Pydantic y llama a `store.add(user_id, …)`. El `user_id` lo pone Python, nunca el modelo.
   Log: `Herramienta create_task ok=True`.
4. **Vuelta 2:** reenvía todo (mensaje + razonamiento cifrado + `function_call`) y añade el resultado, unido por `call_id`:

```json
{ "type": "function_call_output", "call_id": "call_abc", "output": "{\"ok\": true, \"task\": {...}}" }
```

   Ahora el modelo responde con texto: "Apuntado ✅ Mañana a las 12: ir a la cooperativa".
5. **Sin herramientas pedidas → respuesta final.** Si el texto está vacío → `EmptyResponseError`. Si se superan 5 vueltas → `TooManyTurnsError`. En los dos casos, `handle_message` envía la disculpa.

Cada vuelta deja una línea `Agente vuelta=N … tools=[…]` en el log (sin el contenido).
El agente **no** guarda el historial: lo hace `handle_message` con `remember()` cuando el envío ha ido bien (pasos ⑤-⑥).
Coste medido de cada vuelta y de cada parte: ver la medición de tokens en el [Hito 5](../hitos/05-historial.md).
Detalle: [agent loop y herramientas](../conceptos/agent-loop-y-herramientas.md) · [llamada a la API de OpenAI](../conceptos/llamada-api-openai.md).

---

## ⑧ y ⑨ — Enviar la respuesta por WhatsApp

`app/infrastructure/whatsapp_client.py` → `WhatsAppClient.send_text()`

```http
POST https://graph.facebook.com/v25.0/1549.../messages
Authorization: Bearer EAA...                   ← WHATSAPP_ACCESS_TOKEN

{
  "messaging_product": "whatsapp",
  "to": "34600000001",
  "type": "text",
  "text": { "body": "¡Hola! Puedo ayudarte a..." }
}
```

- Meta responde `200` con un id de mensaje → **aceptado** (todavía no entregado).
- Si Meta responde con error (token caducado, número no permitido…) → log `WhatsApp API error <código>: <detalle>`.
  Como estamos en segundo plano, el error no se le puede devolver a nadie: queda en el log.

No hay una línea de log cuando el envío va bien. **Que no aparezca ningún `ERROR` después de la última línea `Agente vuelta=…` significa que Meta aceptó el mensaje.**

---

## ⑩ — Meta entrega el mensaje

Meta lo entrega al móvil desde el número de Kompai (+1 555 184 6515).
Después, Meta envía avisos de estado (`sent`, `delivered`, `read`, o `failed`) al webhook. Kompai **los ignora** por ahora.
⚠️ Con la app **sin publicar**, esos avisos no llegan. Si la entrega falla (por ejemplo, por la ventana de 24 h), no lo veremos en el log.

---

## Línea de tiempo de un ejemplo real (Hito 3, una sola llamada)

Con el agente, el paso ⑦ son 1-3 vueltas (≈ 2-5 s en total). El resto no cambia.

| Hora | Paso | Evento |
|------|------|--------|
| 20:27:06,946 | ③ | Mensaje recibido y validado |
| 20:27:06,9xx | ④ | 200 enviado al remitente |
| 20:27:06,9xx → 09,762 | ⑦ | OpenAI genera la respuesta (2,8 s) |
| 20:27:09,8xx | ⑨ | Envío aceptado por Meta |
| segundos después | ⑩ | Mensaje en el móvil |

**Total: unos 3 segundos**, casi todo en OpenAI.

---

## Los secretos y para qué sirve cada uno

| Secreto | Lo genera | Dirección | Paso |
|---------|-----------|-----------|------|
| `WHATSAPP_VERIFY_TOKEN` | Nosotros | Meta → Kompai (solo al configurar el webhook) | — |
| `WHATSAPP_APP_SECRET` | Meta | Meta → Kompai (firma de cada POST) | ③ |
| `OPENAI_API_KEY` | OpenAI | Kompai → OpenAI | ⑦ |
| `WHATSAPP_ACCESS_TOKEN` | Meta | Kompai → Meta | ⑨ |

---

## Diagnóstico: "no me llega nada"

Recorre los pasos con el log del servidor:

| Lo que ves en el log | Dónde se rompe | Qué hacer |
|----------------------|----------------|-----------|
| Nada | El mensaje no llega al servidor (①-②) | ¿Servidor arrancado? ¿Comando o URL correctos? Con Meta real: ¿app publicada, `messages` suscrito? |
| `firma inválida` / 403 | ③ | App Secret incorrecto (¿el App ID en su lugar?) |
| `Mensaje recibido` pero nada más | ⑤-⑦ no ejecutados | ¿Servidor con el código antiguo? **Reiniciar** |
| `La IA falló…` + traza | ⑦ | Leer la traza: `insufficient credits`, clave inválida, timeout… La usuaria recibe la disculpa |
| `Agente vuelta=… tools=-` y ningún error | ⑨ aceptado | Problema de entrega (⑩): ventana de 24 h, chat equivocado. Escribir al número desde el móvil y repetir |
| `Herramienta … ok=False` | ⑦ | La herramienta rechazó los datos (fecha inválida, tarea inexistente). El modelo recibe el error y debería explicarlo o corregirlo |
| `TooManyTurnsError` en la traza | ⑦ | El modelo pidió herramientas más de 5 vueltas seguidas. La usuaria recibe la disculpa |
| Dice "apuntado" pero `tools=-` en todas las vueltas | ⑦ | El modelo ha fingido: revisar el system prompt (`app/ai/prompts.py`) |
| `WhatsApp API error 401` | ⑨ | Token de WhatsApp caducado (24 h): generar otro y reiniciar |
| `WhatsApp API error … 131030` | ⑨ | El número no está en la lista de destinatarios permitidos |

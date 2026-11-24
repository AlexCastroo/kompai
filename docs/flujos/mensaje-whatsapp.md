# Flujo: de tu mensaje a la respuesta en WhatsApp

Estado: **Hito 3** (respuestas con OpenAI). Se actualizará en cada hito.

Este documento sigue **un mensaje concreto** por todo el sistema, con los datos que viajan en cada paso y el código que lo hace.
Ejemplo real (24/11/2026, 20:27):

```
2026-11-24 20:27:06,946 INFO app.api.whatsapp_webhook: Mensaje recibido id=wamid.SIMULATED.1795548426 type=text
 ▕  127.0.0.1:65367 - "POST /webhook/whatsapp HTTP/1.1" 200
2026-11-24 20:27:09,762 INFO app.ai.responder: OpenAI model=gpt-5.4-mini status=completed tokens_in=133 tokens_out=100 time=2.8s
```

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
      │                               │                                     │ OpenAIResponder  ai/responder │ ◄──► OpenAI
      │                               │                                     └───────────────────────────────┘     (2,8 s)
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
2. `lifespan` crea **dos clientes compartidos** y los guarda en `app.state`:
   - `app.state.http`: un `httpx.AsyncClient` para hablar con Meta.
   - `app.state.openai`: un `AsyncOpenAI`, con un timeout de 30 s y 2 reintentos.
3. Registra las rutas: `/health` y `/webhook/whatsapp`.

En el log aparece `Application startup complete`.
⚠️ **Si cambias el código de forma importante o el `.env`, reinicia el servidor.** Es lo que hizo falta en la primera prueba del Hito 3.

---

## ① y ② — El mensaje entra (Meta o simulador)

**Real:** la usuaria escribe al +1 555 184 6515 → Meta envía un `POST` a la URL del webhook a través de ngrok.
**Simulado:** `uv run python -m scripts.simulate_message 34674154366 "Hola, ¿qué puedes hacer?"`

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
          "from": "34674154366",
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
| 3g | `background_tasks.add_task(handle_message, incoming, whatsapp, responder)` | — |

FastAPI inyecta `whatsapp` (con `get_whatsapp_client`) y `responder` (con `get_responder`) usando los clientes compartidos del paso 0.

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
¿type == "text" y hay texto?
   ├─ no  → reply = "Por ahora solo entiendo mensajes de texto."
   └─ sí  → reply = await responder.reply(texto)       ← paso ⑦
              └─ si lanza cualquier error → log + reply = "Lo siento, ahora mismo no puedo responder…"
```

`handle_message` **no sabe** que existen OpenAI ni WhatsApp: solo usa `responder.reply()` y `sender.send_text()` (ver [inyección de dependencias](../conceptos/inyeccion-de-dependencias.md)).

---

## ⑦ — La llamada a OpenAI

`app/ai/responder.py` → `OpenAIResponder.reply()`

1. **Construye las instrucciones** con la fecha de Madrid: `build_instructions(ahora)`.
2. **Llama a la Responses API** con el cliente compartido:

```http
POST https://api.openai.com/v1/responses
Authorization: Bearer sk-proj-...

{
  "model": "gpt-5.4-mini",
  "instructions": "Eres Kompai, un asistente personal que ayuda a organizar la vida cotidiana.\nHablas en español, con un tono cercano y amable, y tuteas.\n...\nHoy es martes 24 de noviembre de 2026, hora 20:27 (Europe/Madrid).\n...",
  "input": "Hola, ¿qué puedes hacer?",
  "max_output_tokens": 1000,
  "reasoning": { "effort": "low" },
  "store": false
}
```

3. **OpenAI piensa y genera** (2,8 s en el ejemplo). Devuelve:

```json
{
  "status": "completed",
  "output": [
    { "type": "reasoning", ... },
    { "type": "message", "content": [{ "type": "output_text", "text": "¡Hola! Puedo ayudarte a..." }] }
  ],
  "usage": { "input_tokens": 133, "output_tokens": 100 }
}
```

4. **Log** de coste y rendimiento (sin el contenido):
   `OpenAI model=gpt-5.4-mini status=completed tokens_in=133 tokens_out=100 time=2.8s`
5. Si el texto está vacío → `EmptyResponseError` → disculpa.

Detalle completo: [llamada a la API de OpenAI](../conceptos/llamada-api-openai.md).

---

## ⑧ y ⑨ — Enviar la respuesta por WhatsApp

`app/infrastructure/whatsapp_client.py` → `WhatsAppClient.send_text()`

```http
POST https://graph.facebook.com/v25.0/1549.../messages
Authorization: Bearer EAA...                   ← WHATSAPP_ACCESS_TOKEN

{
  "messaging_product": "whatsapp",
  "to": "34674154366",
  "type": "text",
  "text": { "body": "¡Hola! Puedo ayudarte a..." }
}
```

- Meta responde `200` con un id de mensaje → **aceptado** (todavía no entregado).
- Si Meta responde con error (token caducado, número no permitido…) → log `WhatsApp API error <código>: <detalle>`.
  Como estamos en segundo plano, el error no se le puede devolver a nadie: queda en el log.

No hay una línea de log cuando el envío va bien. **Que no aparezca ningún `ERROR` después de la línea de OpenAI significa que Meta aceptó el mensaje.**

---

## ⑩ — Meta entrega el mensaje

Meta lo entrega al móvil desde el número de Kompai (+1 555 184 6515).
Después, Meta envía avisos de estado (`sent`, `delivered`, `read`, o `failed`) al webhook. Kompai **los ignora** por ahora.
⚠️ Con la app **sin publicar**, esos avisos no llegan. Si la entrega falla (por ejemplo, por la ventana de 24 h), no lo veremos en el log.

---

## Línea de tiempo del ejemplo real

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
| `OpenAI … status=completed` y ningún error | ⑨ aceptado | Problema de entrega (⑩): ventana de 24 h, chat equivocado. Escribir al número desde el móvil y repetir |
| `WhatsApp API error 401` | ⑨ | Token de WhatsApp caducado (24 h): generar otro y reiniciar |
| `WhatsApp API error … 131030` | ⑨ | El número no está en la lista de destinatarios permitidos |

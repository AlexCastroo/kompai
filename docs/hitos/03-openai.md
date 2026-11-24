# Hito 3: Respuestas con OpenAI

**Estado:** 📝 Diseño parcialmente aprobado (2026-11-24): SDK ✅, Responses API ✅, `Europe/Madrid` ✅. Pendientes: personalidad y API key.

> Nota: el SDK `openai` se añadió a `pyproject.toml` antes de aprobar este diseño (fue un error de proceso). Después se aprobó la opción A, así que se mantiene.

## Problema

Hoy Kompai responde `"Eco: <texto>"`. Queremos que entienda el mensaje y responda de forma útil y natural, como un asistente personal.

**Fuera de alcance en este hito:**
- Memoria: cada mensaje se responde **por separado**, sin recordar los anteriores (llegará en la Fase 4).
- Herramientas / function calling: crear tareas, etc. (Hito 4).
- Audios e imágenes (Fase 6).

## Conceptos que hay que entender antes

- [Modelos de lenguaje (LLM)](../conceptos/modelos-de-lenguaje.md): tokens, system prompt, *stateless*, coste.
- [Inyección de dependencias](../conceptos/inyeccion-de-dependencias.md): el "responder" se inyecta igual que el `WhatsAppClient`.

## Flujo propuesto

Solo cambia la caja central. El webhook y el cliente de WhatsApp **no se tocan**.

```
webhook ──► handle_message(message, sender, responder)
                 │
                 ├─ ¿es texto?  no ──► "Por ahora solo entiendo mensajes de texto."
                 │
                 └─ sí ──► responder.reply(texto) ───────► OpenAI (Responses API)
                               │                             instrucciones: quién es Kompai + fecha de hoy
                               │                             entrada: texto de la usuaria
                               │◄── texto generado ─────────
                               │
                               ├─ si OpenAI falla ──► "Lo siento, ahora mismo no puedo responder. Inténtalo en un rato."
                               ▼
                         sender.send_text(...) ──► WhatsApp
```

## Decisiones (para aprobar)

### 1. Cómo hablar con OpenAI

| Opción | Ventajas | Inconvenientes |
|--------|----------|----------------|
| **A. SDK oficial `openai`** (recomendada) | Reintentos y timeouts incluidos, tipos, mantenido por OpenAI; menos código | Una dependencia más; oculta algo el HTTP |
| B. Llamar a la API "a mano" con `httpx` | Se ve cada detalle de la petición HTTP; sin dependencia nueva | Más código que mantener: errores, reintentos, formatos |

Recomendación: **A**. El aprendizaje importante (el agent loop) lo construiremos nosotros igualmente en el Hito 4. Lo que hace el SDK es solo "transporte".

### 2. Qué API de OpenAI

| Opción | Notas |
|--------|-------|
| **Responses API** (recomendada) | La que OpenAI recomienda para proyectos nuevos; soporta function calling (Hito 4) |
| Chat Completions | La API clásica; sigue funcionando, pero ya no es la principal |

### 3. Modelo

Configurable con `OPENAI_MODEL` en `.env`, para poder cambiarlo sin tocar el código.
Cuando esté la API key, se consultará qué modelos tiene disponibles tu cuenta y se elegirá uno **pequeño y barato** para desarrollar.
Los precios se comprueban en la página oficial de OpenAI; no se dan por supuestos.

### 4. Personalidad (system prompt) — borrador

```
Eres Kompai, un asistente personal que ayuda a organizar la vida cotidiana.
Hablas en español, con un tono cercano y amable.
Respondes de forma breve y clara, como en un chat de WhatsApp (sin títulos ni tablas).
Hoy es {día de la semana} {fecha}, hora {hora} (Europe/Madrid).
Si no sabes algo, lo dices; no inventas datos.
Todavía no puedes guardar tareas ni recordar conversaciones anteriores: si te lo piden, explícalo con naturalidad.
```

La fecha se inserta en cada llamada, porque el modelo no sabe qué día es.
La zona horaria será configurable (`TIMEZONE`).

### 5. Control de coste y errores

- `max_output_tokens` limitado (≈ 500): respuestas cortas y coste acotado.
- Timeout de la llamada a OpenAI: si no responde en un tiempo razonable, se envía el mensaje de disculpa.
- Los logs registran el modelo, el tiempo y los tokens usados; **nunca el contenido** de los mensajes.

## Archivos

| Archivo | Acción | Qué hará |
|---------|--------|----------|
| `app/ai/__init__.py` | Crear | Nueva capa `ai/` |
| `app/ai/responder.py` | Crear | `OpenAIResponder.reply(texto) -> str`: system prompt + llamada a la Responses API |
| `app/application/handle_message.py` | Modificar | Recibe un `Responder` (Protocol) y lo usa en lugar del eco; mensaje de disculpa si falla |
| `app/api/whatsapp_webhook.py` | Modificar (mínimo) | Inyectar el responder con `Depends(get_responder)` |
| `app/config.py` | Modificar | `OPENAI_API_KEY` (SecretStr), `OPENAI_MODEL`, `TIMEZONE` |
| `.env.example` | Modificar | Las variables nuevas |
| `tests/test_handle_message.py` | Crear | Con un `FakeResponder`: texto → respuesta de la IA; error → disculpa; no texto → aviso |
| `tests/test_responder.py` | Crear | El system prompt incluye la fecha; se envían el modelo y el límite correctos (sin llamar a OpenAI) |
| `tests/test_whatsapp_webhook.py` | Modificar | El test del eco pasa a usar un `FakeResponder` |

## Verificación prevista

1. `uv run pytest` en verde, sin llamadas reales a OpenAI.
2. `simulate_message` con "Hola, ¿qué puedes hacer?" → respuesta generada por la IA en el móvil.
3. Probar un error a propósito (por ejemplo, una API key falsa) → llega el mensaje de disculpa y el log explica la causa.

## Preguntas abiertas para ti

1. ¿Apruebas las opciones recomendadas (SDK + Responses API)?
2. ¿Quieres cambiar algo de la personalidad: tono, tuteo/usted, nombre de la usuaria?
3. ¿La zona horaria es `Europe/Madrid`?

## Preguntas de comprobación (para después del hito)

1. Si escribes "me llamo Ana" y después "¿cómo me llamo?", ¿qué responderá Kompai? ¿Por qué?
2. ¿Dónde se pone la fecha de hoy y por qué hace falta?
3. Si OpenAI se cae, ¿qué ve la usuaria? ¿Y qué queda en el log?

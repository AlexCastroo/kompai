# Hito 3: Respuestas con OpenAI

**Estado:** ✅ Hecho (2026-11-24)

Decisiones aprobadas:
- SDK oficial `openai` + Responses API.
- Modelo `gpt-5.4-mini` (configurable con `OPENAI_MODEL`).
- Personalidad: el borrador de este documento, tal cual.
- Zona horaria `Europe/Madrid` + dependencia `tzdata` (Windows no trae la base de datos de zonas horarias que usa `zoneinfo`).

Detalle técnico: los modelos `gpt-5.x` son de **razonamiento**: "piensan" antes de responder y esos tokens de razonamiento **cuentan dentro de `max_output_tokens`**.
Por eso el esfuerzo de razonamiento será configurable (`OPENAI_REASONING_EFFORT`, bajo por defecto) y una respuesta vacía se tratará como error.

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

## Preguntas abiertas (resueltas)

1. SDK + Responses API → ✅ aprobado.
2. Personalidad → ✅ el borrador, tal cual.
3. Zona horaria → ✅ `Europe/Madrid`.

---

## Lo que pasó realmente (diario)

### Construido

Todo lo de la tabla de archivos, más:
- `scripts/ask_ai.py`: llamada real a OpenAI desde la terminal, sin WhatsApp (`--show-prompt` muestra las instrucciones).
- `store=False` en la llamada: OpenAI no guarda las conversaciones. Añadido por privacidad; no estaba en el diseño.
- Dependencia `tzdata` (aprobada): Windows no trae la base de datos de zonas horarias.
- Documentos: [llamada a la API de OpenAI](../conceptos/llamada-api-openai.md) y el [flujo completo](../flujos/mensaje-whatsapp.md) actualizado.

### Problemas encontrados

| Problema | Causa | Solución |
|----------|-------|----------|
| `ZoneInfoNotFoundError: Europe/Madrid` | Windows no incluye la base de datos IANA que usa `zoneinfo` | Dependencia `tzdata` |
| `429 You have no credits remaining` | Cuenta de OpenAI sin saldo (listar modelos es gratis; generar, no) | Cargar saldo |
| El log de peticiones HTTP no se silenciaba | El SDK de `openai` usa el logger `httpx2`, no `httpx` | Silenciar ambos en `main.py` |
| `simulate_message` respondía 200, pero no llegaba nada al móvil | El servidor seguía ejecutando el código antiguo | Reiniciar el servidor |
| El modelo dijo **"Apuntado en el chat"** sin guardar nada | El system prompt era ambiguo y el modelo pequeño lo interpretó a su manera | ✅ Regla endurecida. Ahora: "Vale 🙂 Mañana: ir a la cooperativa… ¿te lo dejo en nota para la agenda o una alarma?". Ya no finge guardar, aunque no siempre dice explícitamente que no puede |
| Diagnóstico confuso: `getaddrinfo failed` | Era el entorno aislado del asistente (sin red en segundo plano), **no** un fallo de Kompai | Se descartó; el log del servidor real es la fuente de verdad |

### Lección: el system prompt no es una garantía

Ante "Mañana tengo que ir a la cooperativa a las 12…", el modelo respondió *"Apuntado en el chat…"*, pero **no se guardó nada**.
Una usuaria entendería que Kompai se lo recordará. El modelo **entendió perfectamente** la petición (día, hora, lugar, material), pero no tiene manos ni memoria.
Eso llegará con las herramientas (Hito 4) y la base de datos (Fase 4).

Regla aplicada en el prompt (aprobada):

```
Todavía NO puedes guardar tareas, recordatorios ni datos, y NO puedes enviar
avisos más tarde. Nunca digas ni insinúes que has apuntado, guardado o que
recordarás algo. Si te lo piden, di claramente que aún no sabes hacerlo y
sugiere que lo apunten en su agenda o en una alarma del móvil.
```

### Verificación

| # | Prueba | Resultado |
|---|--------|-----------|
| 1 | `uv run pytest` | ✅ 17 tests en verde, sin llamar a OpenAI |
| 2 | `scripts.ask_ai` (llamada real) | ✅ Fecha correcta, tono correcto (~150 tokens de entrada, ~4 s) |
| 3 | `simulate_message` → servidor → OpenAI → WhatsApp | ✅ Respuesta de la IA recibida en el móvil (133 + 100 tokens, 2,8 s) |
| 4 | Error controlado (sin saldo) | ✅ Parcial: la llamada directa mostró `RateLimitError` tras 2 reintentos. Falta ver la disculpa llegar al móvil |

## Preguntas de comprobación (para después del hito)

1. Si escribes "me llamo Ana" y después "¿cómo me llamo?", ¿qué responderá Kompai? ¿Por qué?
2. ¿Dónde se pone la fecha de hoy y por qué hace falta?
3. Si OpenAI se cae, ¿qué ve la usuaria? ¿Y qué queda en el log?

# Hito 7: Historial en PostgreSQL (Fase 4, paso 2)

**Estado:** ✅ Hecho (2026-12-07) · verificado con OpenAI real y Postgres (WhatsApp: token caducado, ver diario) · 110 tests

Decisiones ya tomadas en la conversación: **opción B** (se guardan todos los mensajes; al modelo solo le llegan los recientes) · mismo patrón que el Hito 6 (Protocol + dos almacenes + tests de contrato) · **pgvector justo después** de este hito, como paso aparte.

## Problema

El historial (los últimos 10 mensajes, con reinicio tras 6 h) vive en la RAM del servidor. Al reiniciar, Kompai olvida de qué se estaba hablando: si la usuaria pregunta "¿a qué hora era?" justo después de un reinicio, Kompai no lo sabe.

## Conceptos

Ninguno nuevo: es el mismo patrón del Hito 6. Repasar:
- [ORM SQLAlchemy](../conceptos/orm-sqlalchemy.md) y [migraciones](../conceptos/migraciones-alembic.md) (esta es la segunda migración).
- [Contexto y memoria](../conceptos/contexto-y-memoria.md): el historial es la memoria a corto plazo.
- **Transacción** (en [bases de datos y SQL](../conceptos/bases-de-datos-y-sql.md)): se amplía la ficha con el caso de este hito.

## Alcance

**Dentro:**
- Tabla `messages` (migración `0002`) y `PostgresConversationStore`.
- `Protocol` `ConversationStore` asíncrono; `InMemoryConversationStore` también async (tests rápidos y scripts).
- Guardar el intercambio (mensaje de la usuaria + respuesta) en **una sola transacción**.
- Si falla el guardado del historial tras enviar la respuesta: se registra y se sigue.

**Fuera (y por qué):**
- Borrar conversaciones (por petición o por antigüedad) → con la memoria a largo plazo.
- Candado compartido → Hito 8.
- pgvector → paso aparte justo después de este hito.
- Guardar herramientas o razonamiento → igual que en el Hito 5: solo texto.

## Decisiones

### 1. Opción B: se guarda todo, se envía lo reciente

No se borra ningún mensaje. `recent()` pide a Postgres los **10 últimos** de esa usuaria; si el más reciente tiene **más de 6 h**, devuelve una lista vacía (conversación nueva). Las reglas del Hito 5 no cambian; solo dónde se guardan los mensajes.

Consecuencia: la tabla crece con cada mensaje. Con el índice `(user_id, at)`, pedir los 10 últimos sigue siendo instantáneo aunque haya millones.

### 2. La tabla `messages`

| Columna | Tipo | Notas |
|---------|------|-------|
| `id` | entero, autoincremental | Clave primaria |
| `user_id` | texto, obligatorio | Número de WhatsApp |
| `role` | texto, obligatorio | Solo `user` o `assistant` (restricción `CHECK` en la base) |
| `text` | texto, obligatorio | |
| `at` | fecha y hora con zona, obligatorio | La pone Kompai (no `now()` de Postgres): es la hora que se usa para las 6 h |

Índice en `(user_id, at)`.

### 3. Orden: por hora y después por id

El mensaje de la usuaria y la respuesta se guardan con **la misma hora**. Ordenar solo por `at` podría poner la respuesta antes que la pregunta. Se ordena por `at` y, a igual hora, por `id` (el orden en que se insertaron).

### 4. El intercambio, en una transacción

Hoy `remember()` hace dos `add()` seguidos. En la base de datos serían dos operaciones: si la segunda falla, el historial queda con una pregunta sin respuesta.

→ El método de escritura pasa a ser **`add_messages(user_id, messages)`**: recibe una lista de `ChatMessage` y los guarda **todos o ninguno** (una transacción). `remember()` le pasa los dos mensajes. Los tests lo usan también para preparar historiales.

### 5. La interfaz

```python
class ConversationStore(Protocol):
    @property
    def max_messages(self) -> int: ...
    async def recent(self, user_id: str, now: datetime) -> list[ChatMessage]: ...
    async def add_messages(self, user_id: str, messages: list[ChatMessage]) -> None: ...
```

- Vive en `app/domain/conversation.py`, junto a `ChatMessage`.
- `PostgresConversationStore` devuelve `ChatMessage` (dominio), nunca filas de SQLAlchemy.
- Pasan a async: `Agent.remember()`, `Responder.remember()` y su llamada en `handle_message`; `ask_ai` y `token_lab` siguen con el almacén en memoria.

### 6. Si falla el guardado

`handle_message` guarda el historial **después** de que WhatsApp acepte el envío. Si en ese momento Postgres falla, la usuaria **ya tiene su respuesta**: se registra el error (sin contenido) y se sigue. Solo se pierde ese intercambio del historial.
Si Postgres falla **al leer** el historial (al empezar a responder), el agente falla y la usuaria recibe la disculpa de siempre (ya existe).

## Archivos

| Archivo | Acción | Qué |
|---------|--------|-----|
| `app/domain/conversation.py` | Modificar | `Protocol` `ConversationStore` |
| `app/infrastructure/conversation_store.py` | Modificar | `InMemoryConversationStore` async con `add_messages` + `PostgresConversationStore` |
| `app/infrastructure/db.py` | Modificar | `MessageRow` |
| `migrations/versions/0002_create_messages.py` | Nuevo | Tabla `messages` |
| `app/ai/agent.py`, `app/application/handle_message.py` | Modificar | `await`, `remember` async, error al guardar |
| `app/main.py` | Modificar | `PostgresConversationStore` |
| `scripts/ask_ai.py`, `scripts/token_lab.py` | Modificar | `await` |
| `tests/test_conversation_store.py` | Modificar | Contrato para los dos almacenes |
| `tests/test_agent.py`, `tests/test_handle_message.py`, `tests/test_db.py` | Modificar | `await`, error al guardar, columnas de `messages` |
| `docs/conceptos/bases-de-datos-y-sql.md`, `docs/ESTADO.md` | Modificar | Transacciones; estado |

## Verificación prevista

1. `uv run pytest`: todo verde (los de Postgres, también saltados con Postgres parado).
2. Sin aplicar la migración `0002`, la app no arranca y pide `uv run alembic upgrade head`.
3. Prueba real: "Apúntame la cooperativa mañana a las 12" → **reiniciar el servidor** → "¿A qué hora era?" → en el log `Historial mensajes=2` y la respuesta sin herramientas (`tools=-`).
4. `docker compose exec db psql -U kompai -c "SELECT user_id, role, at FROM messages;"` → los mensajes en orden (sin mostrar el texto en el log).

## Preguntas de comprobación (para después del hito)

1. Con la opción B, ¿qué pasa con un mensaje de hace 3 días? ¿Está en la base? ¿Lo ve el modelo?
2. ¿Por qué se ordena por `at` **y** por `id`?
3. ¿Qué es una transacción y qué problema evita en `add_messages`?
4. Si Postgres cae justo después de enviar la respuesta por WhatsApp, ¿qué ve la usuaria y qué se pierde?
5. ¿Por qué `at` la pone Kompai y no `now()` de Postgres?

---

## Lo que pasó realmente (diario)

### Construido (rama `hito-07-historial-postgresql`, siempre con el test primero)

1. **Historial asíncrono:** `Protocol` `ConversationStore`; `add()` → `add_messages(lista)`; `remember()` async. Si guardar el historial falla tras enviar, se registra (sin contenido) y se sigue.
2. **Migración `0002`:** tabla `messages` con `CHECK` del rol e índice `(user_id, at)`. `downgrade` probado.
3. **`PostgresConversationStore`** con tests de contrato (memoria y Postgres): mismo orden a igual hora, todo o nada, sobrevive a una instancia nueva, y no mezcla conversaciones separadas por un silencio largo.
4. **La app usa el historial en Postgres** (misma fábrica de sesiones que las tareas).

Tests: 94 → **110**.

### Verificación real

| Prueba | Resultado |
|--------|-----------|
| `pytest` con Postgres / parado | 110 passed / 81 passed, 29 skipped |
| Arrancar sin la migración `0002` | No arranca: "aplicada: 0001, última: 0002. Ejecuta: uv run alembic upgrade head" |
| Flujo por `simulate_message` | WhatsApp `401` (token caducado) → **no se guarda historial** (correcto: solo se guarda si el envío se acepta). 0 filas en `messages` |
| OpenAI real + Postgres, en **dos procesos** (script temporal = `handle_message` sin WhatsApp) | 1º: "Apúntame ir a la cooperativa mañana a las 12" → guardado. 2º proceso: `Historial mensajes=2` → "A las 12:00" |
| `SELECT ... FROM messages` | 4 filas; pregunta y respuesta con la misma hora, en orden (`user`, `assistant`) |

⚠️ **No comprobado en el móvil** (token de WhatsApp caducado).
⚠️ En la 2ª pregunta el modelo **llamó a `get_tasks`** aunque tenía la respuesta en el historial (se esperaba `tools=-`). El historial sí llegó; el modelo prefirió comprobarlo. Encaja con el Hito 9 (tareas en el contexto).

### Problemas y cómo se resolvieron

1. **Con la opción B se mezclaban conversaciones.** El almacén en memoria *borraba* lo viejo tras 6 h de silencio; Postgres no borra nada, así que tras el silencio devolvía los 10 últimos, incluidos los de la mañana. Lo detectó el test de contrato `test_long_silence_starts_a_new_conversation[postgres]`. → `recent()` corta en el **primer silencio de más de 6 h** entre dos mensajes (`current_conversation()`, compartida por los dos almacenes). El de memoria también fallaba si nadie llamaba a `recent()` entre medias (test `test_old_conversation_is_not_mixed_with_the_new_one`).
2. **Fallo latente del Hito 6 en los tests:** la fixture `pg_url` usaba `asyncio.run()` y fallaba si la pedía primero una fixture asíncrona. Solo funcionaba por el orden alfabético de los ficheros. → la preparación (conexión + Alembic) se hace en un hilo aparte.
3. **Un carácter nulo literal** se coló en un fichero de test al escribirlo desde la terminal (en vez del texto ` `). → se sustituyó por la secuencia de escape.

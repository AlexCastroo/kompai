# Hito 7: Historial en PostgreSQL (Fase 4, paso 2)

**Estado:** ✅ Diseño aprobado (2026-12-04) · en construcción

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

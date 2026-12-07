# Hito 7: Historial en PostgreSQL — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el historial de conversación se guarde en PostgreSQL (todos los mensajes) y sobreviva a los reinicios, enviando al modelo solo los 10 recientes con la regla de 6 h.

**Architecture:** Mismo patrón que el Hito 6: `Protocol` `ConversationStore` asíncrono con `InMemoryConversationStore` (tests/scripts) y `PostgresConversationStore` (app), tests de contrato, migración `0002`. El intercambio se guarda con `add_messages` en una transacción.

**Tech Stack:** SQLAlchemy 2 async + asyncpg + Alembic (ya instalados), pytest + anyio.

**Spec:** `docs/hitos/07-historial-postgresql.md`

## Global Constraints

- Test primero, ver que falla, código mínimo. Comentarios en español.
- Nunca registrar el texto de los mensajes ni números en el log.
- `PostgresConversationStore` devuelve `ChatMessage` (dominio), nunca `MessageRow`.
- Orden de los mensajes: `at` y, a igual hora, `id`.
- No se borra ningún mensaje en Postgres (opción B).
- `.env` no se lee.
- Antes de parar un proceso en el puerto 8000, comprobar que lo lanzó el asistente.

## Review Focus

1. **Mismo `at` para pregunta y respuesta:** el orden de `recent()` es el de inserción. Test en Task 3 (`test_same_time_keeps_insertion_order`).
2. **Más de 10 mensajes en la base (opción B):** `recent()` devuelve los 10 últimos **en orden cronológico**, no los 10 primeros ni al revés. Cubierto por `test_keeps_only_the_last_max_messages` en contrato (Task 3).
3. **Fallo al guardar tras enviar:** no se propaga; se registra sin contenido. Test en Task 1 (`test_history_save_failure_is_logged_and_ignored`).
4. **Transacción a medias:** si un mensaje de la lista no se puede guardar, no se guarda ninguno. Test en Task 3 (`test_add_messages_is_all_or_nothing`, solo Postgres, con un texto con `\x00`).
5. **Cambio de hora (verano/invierno):** la regla de 6 h usa tiempo real. Cubierto por `test_idle_gap_uses_real_time_across_daylight_saving_change` en contrato (Task 3).

---

### Task 1: Interfaz asíncrona del historial (sin base de datos)

**Files:**
- Modify: `app/domain/conversation.py`, `app/infrastructure/conversation_store.py`, `app/ai/agent.py:43,67,139-146`, `app/application/handle_message.py:37-39,71-73`, `app/main.py` (tipo), `scripts/ask_ai.py`, `scripts/token_lab.py`
- Test: `tests/test_conversation_store.py`, `tests/test_agent.py`, `tests/test_handle_message.py`

**Interfaces:**
- Produces (en `app/domain/conversation.py`):
  ```python
  class ConversationStore(Protocol):
      @property
      def max_messages(self) -> int: ...
      async def recent(self, user_id: str, now: datetime) -> list[ChatMessage]: ...
      async def add_messages(self, user_id: str, messages: list[ChatMessage]) -> None: ...
  ```
- `InMemoryConversationStore.add(...)` desaparece; se sustituye por `add_messages`.
- `async def remember(self, user_id: str, text: str, answer: str) -> None` en `Agent` y en el `Protocol` `Responder`.

- [ ] **Step 1: Tests a async**

`test_conversation_store.py`: `pytestmark = pytest.mark.anyio`, tests `async def`, `await store.recent(...)`, y cada `store.add(ANA, role, text, t)` pasa a `await store.add_messages(ANA, [ChatMessage(role, text, t)])` (helper `msg(role, text, t)` si aclara).
`test_agent.py`: `await conversations.recent(...)`, `await agent.remember(...)`, y `history_with_cooperativa()` pasa a `async` con `add_messages`.
`test_handle_message.py`: `remember` de los dobles pasa a `async def`. Añadir:
```python
@pytest.mark.anyio
async def test_history_save_failure_is_logged_and_ignored(caplog):
    class FailingRemember(FakeResponder):
        async def remember(self, user_id, text, answer):
            raise ConnectionError("Postgres caído")

    sender = FakeSender()
    await handle_message(text_message("Hola secreto"), sender, FailingRemember(answer="¡Hola!"), UserLocks())

    assert sender.sent == [("34600111222", "¡Hola!")]   # la usuaria tiene su respuesta
    assert "No se pudo guardar el historial" in caplog.text
    assert "Hola secreto" not in caplog.text
```

- [ ] **Step 2: Ver que fallan** — Run: `uv run pytest -q` → Expected: FAIL (no existe `add_messages`; `remember` no es awaitable; la excepción del nuevo test se propaga).

- [ ] **Step 3: Implementar**

`ConversationStore` en el dominio. `InMemoryConversationStore`: `recent` y `add_messages` async (`add_messages` añade todos y recorta al tope, como hacía `add`). `Agent`: tipo `ConversationStore`, `await self._conversations.recent(...)`, `remember` async con un solo `await add_messages(user_id, [ChatMessage("user", text, now), ChatMessage("assistant", answer, now)])`. `handle_message`: `await responder.remember(...)` dentro de `try/except Exception` → `logger.exception("No se pudo guardar el historial del mensaje %s", message.message_id)`. Scripts: `await` donde llamen a `recent`/`remember` (`grep -n "recent\|remember" scripts/`).

- [ ] **Step 4: Ver que pasan** — Run: `uv run pytest -q` → Expected: todo verde (94 + 1).

- [ ] **Step 5: Commit** — `Hito 7: historial asíncrono (Protocol ConversationStore, add_messages)`.

---

### Task 2: Migración de la tabla `messages`

**Files:**
- Modify: `app/infrastructure/db.py`
- Create: `migrations/versions/0002_create_messages.py`
- Test: `tests/test_db.py`

**Interfaces:**
- Produces: `class MessageRow(Base)` con `__tablename__ = "messages"`: `id` int PK, `user_id` String not null, `role` String not null con `CheckConstraint("role IN ('user', 'assistant')", name="ck_messages_role")`, `text` Text not null, `at` `DateTime(timezone=True)` not null; `Index("ix_messages_user_id_at", "user_id", "at")`.

- [ ] **Step 1: Test que falla** — en `test_db.py`, `test_migration_creates_messages_table(pg_url)`: columnas `== {"id", "user_id", "role", "text", "at"}` (mismo patrón que el de `tasks`).

- [ ] **Step 2: Ver que falla** — Run: `uv run pytest tests/test_db.py -q` → Expected: FAIL (`NoSuchTableError: messages`).

- [ ] **Step 3: Implementar** — `MessageRow` en `db.py`. `uv run alembic revision --autogenerate -m "create messages" --rev-id 0002`, **revisar** que incluye la tabla, el `CHECK` y el índice (si autogenerate omite el `CHECK`, añadirlo a mano), y que `downgrade` borra índice y tabla. Docstrings de `upgrade`/`downgrade` en español.

- [ ] **Step 4: Ver que pasa y aplicar**
Run: `uv run pytest -q` → Expected: verde.
Run: `uv run alembic upgrade head` → `Running upgrade 0001 -> 0002`. `uv run alembic downgrade -1` y `upgrade head` → sin errores.

- [ ] **Step 5: Commit** — `Hito 7: migración de la tabla messages`.

---

### Task 3: `PostgresConversationStore` y tests de contrato

**Files:**
- Modify: `app/infrastructure/conversation_store.py`, `tests/test_conversation_store.py`

**Interfaces:**
- Consumes: `ConversationStore`, `ChatMessage` (Task 1), `MessageRow` (Task 2), `make_engine`, `make_session_factory`, fixture `pg_url` (Hito 6).
- Produces: `PostgresConversationStore(sessions: async_sessionmaker[AsyncSession], max_messages: int, idle: timedelta)`.

- [ ] **Step 1: Contrato**

Fixture `store` parametrizada `["memoria", "postgres"]` como en `test_task_store.py` (`TRUNCATE messages RESTART IDENTITY`), ambos con `max_messages=10, idle=timedelta(hours=6)`. Los tests existentes la usan. `test_recent_returns_a_copy` se mantiene (en Postgres pasa sin más). Añadir:
```python
async def test_same_time_keeps_insertion_order(store):
    t = at(9)
    await store.add_messages(ANA, [ChatMessage("user", "¿Y a qué hora?", t),
                                   ChatMessage("assistant", "A las 12", t)])
    assert [m.role for m in await store.recent(ANA, at(9, 1))] == ["user", "assistant"]

async def test_add_messages_is_all_or_nothing(pg_url):  # solo Postgres
    # el 2º mensaje lleva \x00 (Postgres lo rechaza): no debe quedar el 1º suelto
    ...
    with pytest.raises(Exception):
        await store.add_messages(ANA, [ChatMessage("user", "Hola", at(9)),
                                       ChatMessage("assistant", "a\x00b", at(9))])
    assert await store.recent(ANA, at(9, 1)) == []
```

- [ ] **Step 2: Ver que fallan** — Run: `uv run pytest tests/test_conversation_store.py -q` → Expected: error de importación (`PostgresConversationStore` no existe).

- [ ] **Step 3: Implementar**

`recent`: `select(MessageRow).where(user_id == ...).order_by(MessageRow.at.desc(), MessageRow.id.desc()).limit(max_messages)`; si no hay filas → `[]`; si `now` (en UTC) − `at` del más reciente (en UTC) `> idle` → `[]`; si no, invertir a orden cronológico y convertir a `ChatMessage`. `add_messages`: una sesión, `session.add_all([...])`, un `commit`. Se registra `logger.info("Historial reiniciado por inactividad")` igual que el de memoria.

- [ ] **Step 4: Ver que pasan**
Run: `uv run pytest -q` → Expected: verde; cada test de contrato `[memoria]` y `[postgres]`.
Run: con `docker compose stop db`, `uv run pytest -q -rs` → los de Postgres `SKIPPED`; después `docker compose start db`.

- [ ] **Step 5: Commit** — `Hito 7: PostgresConversationStore con tests de contrato`.

---

### Task 4: La app usa el historial en Postgres + prueba real + documentación

**Files:**
- Modify: `app/main.py`, `docs/hitos/07-historial-postgresql.md`, `docs/ESTADO.md`, `docs/conceptos/bases-de-datos-y-sql.md`

- [ ] **Step 1: Cableado** — En el `lifespan`: `app.state.conversations = PostgresConversationStore(sessions, max_messages=settings.history_max_messages, idle=timedelta(hours=settings.history_idle_hours))`, reutilizando la misma `make_session_factory(engine)` que las tareas. Quitar el comentario "⚠️ Historial en memoria". Run: `uv run pytest -q` → verde.

- [ ] **Step 2: Arranque sin migrar** — `uv run alembic downgrade -1`, arrancar `uvicorn` → Expected: no arranca, pide `uv run alembic upgrade head`. Luego `upgrade head`.

- [ ] **Step 3: Prueba real** (número ficticio si el token de WhatsApp sigue caducado; en ese caso el historial NO se guarda, porque solo se guarda si WhatsApp acepta el envío, y hay que decirlo)
1. `simulate_message <n> "Apúntame ir a la cooperativa mañana a las 12"`.
2. Reiniciar el servidor.
3. `simulate_message <n> "¿A qué hora era?"` → Expected en el log: `Historial mensajes=2` y `tools=-`.
4. `docker compose exec db psql -U kompai -c "SELECT user_id, role, at FROM messages ORDER BY at, id;"`.
Si WhatsApp no acepta el envío, verificar la persistencia con `ask_ai`-like: guardar con `PostgresConversationStore.add_messages` desde un script temporal, reiniciar y comprobar `recent()`; y dejarlo dicho en el diario.

- [ ] **Step 4: Documentación** — Ficha de bases de datos: sección "Transacción" con el caso `add_messages`. Diario del hito (construido, verificación real, problemas), estado `✅ Hecho`. `ESTADO.md`: Hito 7 hecho, siguiente: imagen pgvector y Hito 8.

- [ ] **Step 5: Commit** — `Hito 7: el historial se guarda en PostgreSQL; cierre y documentación`.

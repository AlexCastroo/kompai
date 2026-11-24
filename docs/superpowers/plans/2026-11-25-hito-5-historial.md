# Hito 5: Historial de conversación — Plan de construcción

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que Kompai vea los mensajes recientes de la conversación (máx. 10, reinicio tras 6 h sin escribir) y procese en orden los mensajes seguidos de una misma usuaria.

**Architecture:** Un `InMemoryConversationStore` (mismo patrón que `InMemoryTaskStore`) guarda por usuaria los textos de la conversación; el `Agent` los pone al principio de `input` y guarda el intercambio solo si hay respuesta final. Un `UserLocks` (un `asyncio.Lock` por usuaria, compartido en `app.state`) envuelve todo `handle_message`, así que pensar y enviar van en orden.

**Tech Stack:** Python 3.13, FastAPI, OpenAI Responses API (`store=False`), pytest + anyio. Sin dependencias nuevas.

**Spec:** `docs/hitos/05-historial.md`

## Global Constraints

- Máximo **10** mensajes en el historial; conversación nueva si el **último** mensaje tiene más de **6 h** (`HISTORY_MAX_MESSAGES=10`, `HISTORY_IDLE_HOURS=6`).
- Solo se guarda **texto**: mensaje de la usuaria y respuesta final de Kompai. Nunca `function_call`, `function_call_output` ni razonamiento.
- Si la IA falla (cualquier excepción) **no se guarda nada**. Los mensajes no-texto tampoco se guardan.
- Logs **sin contenido ni número de teléfono**.
- Sin dependencias nuevas. Tests primero (TDD). Comentarios y docs en español, como el resto del repo.
- Ejecutar tests con `uv run pytest`. Baseline: 40 tests en verde.

## Review Focus

1. **El 1º mensaje de una usuaria falla** → el 2º, que esperaba el candado, debe procesarse igualmente (el candado se libera con excepción). Test en Task 2.
2. **Exactamente 6 h** desde el último mensaje → el historial **se conserva** (solo reinicia si el hueco es *mayor* que 6 h). Test en Task 1.
3. **Más de 10 mensajes guardados** → el almacén no crece: solo conserva los 10 últimos. Test en Task 1.
4. **Fechas con zona horaria**: todas las horas que se guardan y comparan son *aware* (`self._now(self._tz)`); mezclar naive y aware lanza `TypeError`. Los tests usan fechas con `tzinfo`. Task 1 y 3.
5. **Usuarias distintas no se esperan** entre sí (el candado es por usuaria, no global). Test en Task 2.

---

### Task 1: Mensaje de conversación y almacén en memoria

**Files:**
- Create: `app/domain/conversation.py`
- Create: `app/infrastructure/conversation_store.py`
- Test: `tests/test_conversation_store.py`

**Interfaces:**
- Produces:
  - `Role = Literal["user", "assistant"]`
  - `@dataclass(frozen=True) class ChatMessage: role: Role; text: str; at: datetime`
  - `class InMemoryConversationStore(max_messages: int, idle: timedelta)`
    - `recent(user_id: str, now: datetime) -> list[ChatMessage]` — en orden cronológico; si `now - último.at > idle`, borra el historial de esa usuaria, registra `logger.info("Historial reiniciado por inactividad")` y devuelve `[]`. Devuelve una **copia** de la lista.
    - `add(user_id: str, role: Role, text: str, at: datetime) -> None` — añade y descarta los más viejos por encima de `max_messages`.
    - `max_messages` (propiedad de solo lectura) — el agente la usa para el log.

- [ ] **Step 1: Escribir los tests que fallan** en `tests/test_conversation_store.py`

Constantes: `MADRID = ZoneInfo("Europe/Madrid")`, `ANA = "34600000001"`, `BEA = "34600000002"`, `def at(h, m=0): return datetime(2026, 11, 25, h, m, tzinfo=MADRID)`, `def make(): return InMemoryConversationStore(max_messages=10, idle=timedelta(hours=6))`.

```python
def test_recent_returns_messages_in_order():
    store = make()
    store.add(ANA, "user", "Mañana a las 12 voy a la cooperativa", at(9))
    store.add(ANA, "assistant", "Apuntado ✅", at(9, 1))
    assert [(m.role, m.text) for m in store.recent(ANA, at(9, 5))] == [
        ("user", "Mañana a las 12 voy a la cooperativa"), ("assistant", "Apuntado ✅")]

def test_keeps_only_the_last_max_messages():
    store = make()
    for i in range(12):
        store.add(ANA, "user", f"m{i}", at(9, i))
    texts = [m.text for m in store.recent(ANA, at(10))]
    assert texts == [f"m{i}" for i in range(2, 12)]

def test_long_silence_starts_a_new_conversation():
    store = make()
    store.add(ANA, "user", "Hola", at(9))
    assert store.recent(ANA, at(15, 1)) == []
    store.add(ANA, "user", "Otra vez", at(15, 1))
    assert [m.text for m in store.recent(ANA, at(15, 2))] == ["Otra vez"]

def test_exactly_idle_time_keeps_history():
    store = make()
    store.add(ANA, "user", "Hola", at(9))
    assert [m.text for m in store.recent(ANA, at(15))] == ["Hola"]

def test_gap_is_measured_from_the_last_message():
    store = make()
    store.add(ANA, "user", "Primero", at(9))
    store.add(ANA, "user", "Segundo", at(14))
    assert [m.text for m in store.recent(ANA, at(19, 30))] == ["Primero", "Segundo"]

def test_users_do_not_see_each_other():
    store = make()
    store.add(ANA, "user", "Soy Ana", at(9))
    assert store.recent(BEA, at(9, 1)) == []

def test_recent_returns_a_copy():
    store = make()
    store.add(ANA, "user", "Hola", at(9))
    store.recent(ANA, at(9, 1)).clear()
    assert len(store.recent(ANA, at(9, 1))) == 1
```

- [ ] **Step 2: Ejecutar y comprobar que fallan**

Run: `uv run pytest tests/test_conversation_store.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'app.infrastructure.conversation_store'`

- [ ] **Step 3: Implementar `ChatMessage` y `InMemoryConversationStore`**

`dict[str, list[ChatMessage]]` por usuaria; en `add`, recortar con `lista[-max_messages:]`. Docstring con el mismo aviso ⚠️ que `InMemoryTaskStore` (se pierde al reiniciar; PostgreSQL en la Fase 4).

- [ ] **Step 4: Ejecutar y comprobar que pasan**

Run: `uv run pytest tests/test_conversation_store.py -v` → 7 passed. Después `uv run pytest -q` → 47 passed.

- [ ] **Step 5: Commit**

```bash
git add app/domain/conversation.py app/infrastructure/conversation_store.py tests/test_conversation_store.py
git commit -m "Hito 5: almacén del historial de conversación en memoria"
```

---

### Task 2: Candado por usuaria en `handle_message`

**Files:**
- Create: `app/application/user_locks.py`
- Modify: `app/application/handle_message.py`
- Modify: `tests/test_handle_message.py`
- Create: `docs/conceptos/concurrencia-y-candados.md`

**Interfaces:**
- Produces:
  - `class UserLocks` con `for_user(user_id: str) -> asyncio.Lock` (siempre el mismo `Lock` para el mismo `user_id`; creado la primera vez).
  - `handle_message(message, sender, responder, locks: UserLocks) -> None` — **nuevo 4º parámetro obligatorio**. Todo el cuerpo actual va dentro de `async with locks.for_user(message.sender):`.

- [ ] **Step 1: Adaptar los tests existentes y escribir los nuevos** en `tests/test_handle_message.py`

Los 4 tests existentes pasan `UserLocks()` como 4º argumento. Nuevo doble:

```python
class SlowResponder:
    """Tarda un poco y apunta cuándo empieza y termina cada mensaje."""
    def __init__(self, fail_on: str | None = None):
        self.events: list[str] = []
        self.fail_on = fail_on
    async def reply(self, user_id: str, text: str) -> str:
        self.events.append(f"empieza {text}")
        await asyncio.sleep(0.01)
        self.events.append(f"termina {text}")
        if text == self.fail_on:
            raise RuntimeError("OpenAI caído")
        return f"R: {text}"
```

`def msg(text, sender="34600111222"): return IncomingMessage(message_id=f"wamid.{text}", sender=sender, type="text", text=text)`

```python
async def test_same_user_messages_are_processed_one_after_another():
    sender, responder, locks = FakeSender(), SlowResponder(), UserLocks()
    await asyncio.gather(handle_message(msg("uno"), sender, responder, locks),
                         handle_message(msg("dos"), sender, responder, locks))
    assert responder.events == ["empieza uno", "termina uno", "empieza dos", "termina dos"]
    assert [body for _, body in sender.sent] == ["R: uno", "R: dos"]

async def test_different_users_do_not_wait_for_each_other():
    sender, responder, locks = FakeSender(), SlowResponder(), UserLocks()
    await asyncio.gather(handle_message(msg("ana", "34600000001"), sender, responder, locks),
                         handle_message(msg("bea", "34600000002"), sender, responder, locks))
    assert responder.events[:2] == ["empieza ana", "empieza bea"]

async def test_failure_releases_the_lock_for_the_next_message():
    sender, responder, locks = FakeSender(), SlowResponder(fail_on="uno"), UserLocks()
    await asyncio.gather(handle_message(msg("uno"), sender, responder, locks),
                         handle_message(msg("dos"), sender, responder, locks))
    assert [body for _, body in sender.sent] == [APOLOGY_MESSAGE, "R: dos"]
```

(Todos con `@pytest.mark.anyio`, como los existentes.)

- [ ] **Step 2: Ejecutar y comprobar que fallan**

Run: `uv run pytest tests/test_handle_message.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'app.application.user_locks'`

- [ ] **Step 3: Implementar `UserLocks` y el candado en `handle_message`**

`UserLocks` guarda un `dict[str, asyncio.Lock]`. Docstring: solo vale con **un proceso** de servidor; con varios hará falta un candado compartido (Fase 4).

- [ ] **Step 4: Ejecutar y comprobar que pasan**

Run: `uv run pytest tests/test_handle_message.py -v` → 7 passed.
(`tests/test_whatsapp_webhook.py` fallará hasta la Task 4, porque el webhook aún llama a `handle_message` con 3 argumentos. Es esperado.)

- [ ] **Step 5: Escribir la ficha `docs/conceptos/concurrencia-y-candados.md`**

Formato de las fichas: qué es → por qué lo necesitamos → cómo funciona → dónde está en Kompai → errores típicos. Contenido: dos mensajes seguidos en segundo plano se ejecutan a la vez (`await` cede el turno); diagrama de la carrera sin candado (el 2º lee el historial antes de que el 1º guarde; respuestas desordenadas); `asyncio.Lock` = "turno" por usuaria; `async with` lo libera aunque haya excepción; límite: solo dentro de un proceso.

- [ ] **Step 6: Commit**

```bash
git add app/application/user_locks.py app/application/handle_message.py tests/test_handle_message.py docs/conceptos/concurrencia-y-candados.md
git commit -m "Hito 5: candado por usuaria para procesar en orden los mensajes seguidos"
```

---

### Task 3: El agente usa y guarda el historial; system prompt

**Files:**
- Modify: `app/ai/agent.py`
- Modify: `app/ai/prompts.py`
- Modify: `tests/test_agent.py`
- Modify: `tests/test_prompts.py`
- Modify: `docs/conceptos/contexto-y-memoria.md` (marcar "Historial reciente" como ✅ Hito 5)

**Interfaces:**
- Consumes: `InMemoryConversationStore.recent/add/max_messages`, `ChatMessage` (Task 1).
- Produces: `Agent.__init__(client, store, conversations: InMemoryConversationStore, model, timezone, max_output_tokens, reasoning_effort, max_turns=5, now=datetime.now)` — `conversations` es **nuevo y obligatorio**, va justo después de `store`. `reply(user_id, text)` no cambia de firma.

- [ ] **Step 1: Escribir los tests que fallan**

En `tests/test_agent.py`: `make_agent(script, store, max_turns=5, conversations=None)` crea por defecto `InMemoryConversationStore(max_messages=10, idle=timedelta(hours=6))` y lo pasa al `Agent`. La hora fija ya existente es `datetime(2026, 11, 24, 9, 5, tzinfo=tz)`; `MADRID = ZoneInfo("Europe/Madrid")`.

```python
async def test_history_goes_before_the_new_message():
    conversations = InMemoryConversationStore(10, timedelta(hours=6))
    conversations.add(ANA, "user", "Mañana a las 12 voy a la cooperativa", datetime(2026, 11, 24, 8, 0, tzinfo=MADRID))
    conversations.add(ANA, "assistant", "Apuntado ✅", datetime(2026, 11, 24, 8, 1, tzinfo=MADRID))
    script = ScriptedResponses(model_turn(text="A las 12 😊"))
    await make_agent(script, InMemoryTaskStore(), conversations=conversations).reply(ANA, "¿y a qué hora era?")
    assert script.calls[0]["input"] == [
        {"role": "user", "content": "Mañana a las 12 voy a la cooperativa"},
        {"role": "assistant", "content": "Apuntado ✅"},
        {"role": "user", "content": "¿y a qué hora era?"},
    ]

async def test_exchange_is_saved_after_the_final_answer():
    conversations = InMemoryConversationStore(10, timedelta(hours=6))
    script = ScriptedResponses(model_turn(text="¡Hola!"))
    await make_agent(script, InMemoryTaskStore(), conversations=conversations).reply(ANA, "Hola")
    saved = conversations.recent(ANA, datetime(2026, 11, 24, 9, 6, tzinfo=MADRID))
    assert [(m.role, m.text) for m in saved] == [("user", "Hola"), ("assistant", "¡Hola!")]

async def test_tool_calls_are_not_saved_in_history():
    # guion de test_tool_call_is_executed_and_result_sent_back (create_task → texto)
    ...
    assert [(m.role, m.text) for m in saved] == [
        ("user", "Mañana tengo que ir a Correos"), ("assistant", "Apuntado ✅ Mañana: ir a Correos")]

async def test_nothing_is_saved_when_the_ai_fails():
    conversations = InMemoryConversationStore(10, timedelta(hours=6))
    script = ScriptedResponses(model_turn(text="   "))
    with pytest.raises(EmptyResponseError):
        await make_agent(script, InMemoryTaskStore(), conversations=conversations).reply(ANA, "Hola")
    assert conversations.recent(ANA, datetime(2026, 11, 24, 9, 6, tzinfo=MADRID)) == []

async def test_history_size_is_logged_without_content(caplog):
    caplog.set_level(logging.INFO)
    # historial con 2 mensajes como en el primer test, mensaje "secreto"
    ...
    assert "Historial mensajes=2 tope=no" in caplog.text
    assert "secreto" not in caplog.text and ANA not in caplog.text
```

(`test_tool_calls_are_not_saved_in_history` y `test_history_size_is_logged_without_content` completan el guion como indica el comentario. `test_tool_call_is_executed_and_result_sent_back` existente: sus índices `second_input[1]`/`[2]` siguen valiendo porque el historial está vacío.)

En `tests/test_prompts.py`:

```python
def test_instructions_say_it_sees_recent_messages():
    instructions = build_instructions(NOW)
    assert "No recuerdas los mensajes anteriores" not in instructions
    assert "Ves los mensajes recientes de la conversación" in instructions
```

- [ ] **Step 2: Ejecutar y comprobar que fallan**

Run: `uv run pytest tests/test_agent.py tests/test_prompts.py -v`
Expected: FAIL con `TypeError: Agent.__init__() got an unexpected keyword argument 'conversations'` y el assert del prompt.

- [ ] **Step 3: Implementar**

En `Agent.reply`: `now = self._now(self._tz)` una sola vez al principio (sirve para las instrucciones, para `recent` y para guardar los dos mensajes); `history = self._conversations.recent(user_id, now)`; `logger.info("Historial mensajes=%d tope=%s", len(history), "sí" if len(history) >= self._conversations.max_messages else "no")`; `conversation = [{"role": m.role, "content": m.text} for m in history] + [{"role": "user", "content": text}]`. Justo antes del `return answer`: `add(user_id, "user", text, now)` y `add(user_id, "assistant", answer, now)`. Actualizar el docstring de `Agent` (ya no dice "todavía no hay historial").

En `SYSTEM_PROMPT` (`app/ai/prompts.py`): quitar la línea `- No recuerdas los mensajes anteriores de esta conversación.` y añadir en su lugar, **fuera** de "Limitaciones actuales" (justo antes de ese bloque), el texto exacto del diseño:
`Ves los mensajes recientes de la conversación (de las últimas horas). Lo anterior no lo ves: para saber qué tiene pendiente, usa get_tasks.`

- [ ] **Step 4: Ejecutar y comprobar que pasan**

Run: `uv run pytest tests/test_agent.py tests/test_prompts.py -v` → todo verde.

- [ ] **Step 5: Actualizar `docs/conceptos/contexto-y-memoria.md`**

En el diagrama: `← memoria a corto plazo (Hito 5)` → `← memoria a corto plazo (Hito 5 ✅)`; y marcar herramientas como `← Hito 4 ✅`.

- [ ] **Step 6: Commit**

```bash
git add app/ai/agent.py app/ai/prompts.py tests/test_agent.py tests/test_prompts.py docs/conceptos/contexto-y-memoria.md
git commit -m "Hito 5: el agente envía y guarda el historial reciente"
```

---

### Task 4: Conexión (configuración, arranque, webhook, ask_ai)

**Files:**
- Modify: `app/config.py`
- Modify: `app/main.py`
- Modify: `app/api/whatsapp_webhook.py`
- Modify: `tests/test_whatsapp_webhook.py`
- Modify: `scripts/ask_ai.py`

**Interfaces:**
- Consumes: Task 1 (`InMemoryConversationStore`), Task 2 (`UserLocks`, `handle_message(..., locks)`), Task 3 (`Agent(..., conversations=...)`).
- Produces:
  - `Settings.history_max_messages: int = 10`, `Settings.history_idle_hours: float = 6.0`
  - `app.state.conversations: InMemoryConversationStore`, `app.state.user_locks: UserLocks` (creados en el `lifespan`)
  - `get_user_locks(request: Request) -> UserLocks` en `app/api/whatsapp_webhook.py`

- [ ] **Step 1: Adaptar el fixture del webhook**

En `tests/test_whatsapp_webhook.py`, fixture `fake_client`: añadir `app.dependency_overrides[get_user_locks] = lambda: UserLocks()` (los tests usan `TestClient(app)` sin `with`, así que el `lifespan` no se ejecuta y `app.state.user_locks` no existe).

- [ ] **Step 2: Ejecutar y comprobar que falla**

Run: `uv run pytest tests/test_whatsapp_webhook.py -v`
Expected: FAIL con `ImportError: cannot import name 'get_user_locks'`

- [ ] **Step 3: Implementar la conexión**

- `config.py`: los dos campos, con un comentario cada uno.
- `main.py` → `lifespan`: `app.state.conversations = InMemoryConversationStore(max_messages=settings.history_max_messages, idle=timedelta(hours=settings.history_idle_hours))` y `app.state.user_locks = UserLocks()`, con el aviso ⚠️ de memoria.
- `whatsapp_webhook.py`: `get_agent` pasa `conversations=request.app.state.conversations`; nueva dependencia `get_user_locks`; `receive` la recibe (`locks: Annotated[UserLocks, Depends(get_user_locks)]`) y hace `background_tasks.add_task(handle_message, incoming, whatsapp, agent, locks)`.
- `scripts/ask_ai.py`: crear un `InMemoryConversationStore` con los valores de `Settings` y pasarlo al `Agent`; tras cada respuesta imprimir `[historial: N mensaje(s)]` (con `conversations.recent(LOCAL_USER, datetime.now(ZoneInfo(settings.timezone)))`); actualizar el docstring (el agente ya **sí** recuerda los mensajes de la sesión).

- [ ] **Step 4: Suite completa**

Run: `uv run pytest -q` → todo verde (40 + 7 + 3 + 6 = **56 passed**; si el número difiere, que sea porque se cuentan bien los nuevos, no porque falte alguno).

- [ ] **Step 5: Commit**

```bash
git add app/config.py app/main.py app/api/whatsapp_webhook.py tests/test_whatsapp_webhook.py scripts/ask_ai.py
git commit -m "Hito 5: conectar historial y candados al servidor y a ask_ai"
```

---

### Task 5: Verificación real y cierre (con la usuaria)

No hay código. Los procesos lanzados por el asistente no tienen DNS: **las pruebas reales las ejecuta la usuaria** y pega el log.

- [ ] **Step 1: `ask_ai` en modo conversación** (`uv run python -m scripts.ask_ai`)
  1. "Mañana a las 12 voy a la cooperativa" → `create_task`.
  2. "¿y a qué hora era?" → responde "a las 12"; esperado `Historial mensajes=2 tope=no` y, idealmente, `tools=-`.
  3. "Apúntame ir al médico" → pregunta cuándo → "el jueves a las 10" → `create_task` con fecha y hora.
  4. Anotar `tokens_in` de la vuelta 1 con historial (antes ~540 sin historial).
- [ ] **Step 2: WhatsApp** (`uv run fastapi dev` reiniciado + `simulate_message`): el par del Step 1.1-1.2.
- [ ] **Step 3: Mensajes seguidos**: dos `simulate_message` lanzados casi a la vez (dos terminales) → en el log, el 2º empieza después de que el 1º termine; respuestas en orden en el móvil.
- [ ] **Step 4: Cierre de documentación**: diario en `docs/hitos/05-historial.md` (resultados reales, tokens), estado ✅ en `docs/README.md` y `docs/ESTADO.md`, flujo `docs/flujos/mensaje-whatsapp.md` (candado + historial en el paso ⑦), y repasar las preguntas de comprobación.
- [ ] **Step 5: Commit** `Hito 5: cierre (verificación real y documentación)`.

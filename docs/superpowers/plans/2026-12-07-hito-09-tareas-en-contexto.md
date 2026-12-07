# Hito 9: Tareas pendientes en el contexto — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el modelo vea las tareas pendientes en el system prompt y se ahorre la vuelta de `get_tasks`.

**Architecture:** `build_instructions(moment, pending)` añade al final del prompt una sección con las pendientes (tope 30). El agente lee `await store.list(user_id)` en cada vuelta y reconstruye las instrucciones.

**Tech Stack:** Python, pytest + anyio, `scripts/token_lab.py` para medir.

**Spec:** `docs/hitos/09-tareas-en-contexto.md`

## Global Constraints

- Test primero. Comentarios en español.
- Nunca registrar títulos ni notas: solo el número de tareas.
- Tope: 30 tareas; las primeras de `list()` (ya ordenadas por fecha y hora, sin fecha al final).
- La sección de tareas va al **final** del prompt.
- Medición "antes" en `main`, **antes** de cambiar el código.

## Review Focus

1. **Sin tareas:** el prompt dice "ninguna" (no una sección vacía ni rota). Test en Task 1 (`test_no_pending_tasks`).
2. **Más de 30:** exactamente 30 líneas + "hay N más; usa get_tasks". Test en Task 1 (`test_pending_list_is_capped`).
3. **Tarea creada en la vuelta 1:** aparece en las instrucciones de la vuelta 2. Test en Task 2 (`test_pending_tasks_are_refreshed_every_turn`).
4. **Texto de la tarea con saltos de línea o llaves `{}`:** no rompe el formato (`str.format` no se aplica a los títulos; los saltos se sustituyen por espacios). Test en Task 1 (`test_task_text_cannot_break_the_prompt`).
5. **Privacidad en el log:** solo `Tareas en contexto=N`. Test en Task 2 (`test_pending_count_is_logged_without_content`).

---

### Task 1: Medición "antes" y prompt con tareas

**Files:**
- Modify: `app/ai/prompts.py`, `scripts/ask_ai.py`
- Test: `tests/test_prompts.py`

**Interfaces:**
- Produces: `build_instructions(moment: datetime, pending: list[Task]) -> str` y la constante `MAX_TASKS_IN_CONTEXT = 30`.

- [ ] **Step 0: Medir antes** — en `main` (sin cambios): `uv run python -m scripts.token_lab --flujo editar` y `--flujo largo`. Guardar en el diario: vueltas y tokens de entrada por mensaje y totales (los informes quedan en `logs/`).

- [ ] **Step 1: Tests que fallan** — en `test_prompts.py`, los existentes pasan a `build_instructions(NOW, [])`. Nuevos:
  - `test_pending_tasks_go_at_the_end`: con `Task(id=3, user_id="x", title="Ir a la cooperativa", due_date=date(2026,11,25), due_time=time(12,0))` y `Task(id=5, ..., title="Llamar al fontanero")` → contiene `"- #3 Ir a la cooperativa · miércoles 2026-11-25 · 12:00"` y `"- #5 Llamar al fontanero · sin fecha"`; `instructions.rstrip().endswith("sin fecha")`; contiene `"Tareas pendientes ahora (2):"`.
  - `test_notes_are_included`: notas → `"· notas: Llevar la tarjeta"`.
  - `test_no_pending_tasks`: `[]` → contiene `"Tareas pendientes ahora: ninguna."`.
  - `test_pending_list_is_capped`: 35 tareas → 30 líneas que empiezan por `"- #"` y `"Hay 5 más: usa get_tasks para verlas."`.
  - `test_task_text_cannot_break_the_prompt`: título `"Comprar {pan}\nY leche"` → contiene `"Comprar {pan} Y leche"` y no lanza.
  - `test_instructions_explain_ids_come_from_the_list`: contiene `"usa el id de la lista"` y ya no `"averigua su id con get_tasks"`.

- [ ] **Step 2: Ver que fallan** — `uv run pytest tests/test_prompts.py -q` → FAIL (`build_instructions` no admite `pending`).

- [ ] **Step 3: Implementar** — La sección de tareas se **concatena** después de `SYSTEM_PROMPT.format(...)` (no dentro del `format`, para que `{}` en un título no rompa nada). Reglas del prompt: para completar/editar, "usa el id de la lista de tareas pendientes"; `get_tasks` "solo para tareas ya hechas o si la lista dice que hay más". Quitar "Lo anterior no lo ves: para saber qué tiene pendiente, usa get_tasks" y sustituirlo por "Tus tareas pendientes están al final de estas instrucciones, siempre al día". Día de la semana con `DAYS`. `scripts/ask_ai.py`: `build_instructions(now, [])` (solo imprime el prompt base).

- [ ] **Step 4: Ver que pasan** — `uv run pytest -q` → verde salvo los tests del agente que dependan de la firma (se arreglan en Task 2; si alguno falla aquí, pasar `[]` en el agente de forma provisional).

- [ ] **Step 5: Commit** — `Hito 9: las tareas pendientes al final del system prompt`.

---

### Task 2: El agente lee las pendientes en cada vuelta

**Files:**
- Modify: `app/ai/agent.py:61-90`
- Test: `tests/test_agent.py`

**Interfaces:**
- Consumes: `build_instructions(moment, pending)` (Task 1), `TaskStore.list(user_id)`.

- [ ] **Step 1: Tests que fallan**
  - `test_pending_tasks_are_in_the_instructions`: store con una tarea "Ir a Correos" → `"Ir a Correos" in script.calls[0]["instructions"]`.
  - `test_pending_tasks_are_refreshed_every_turn`: vuelta 1 pide `create_task` "Ir a Correos"; vuelta 2 texto → `"Ir a Correos" not in calls[0]["instructions"]` y `"Ir a Correos" in calls[1]["instructions"]`.
  - `test_pending_count_is_logged_without_content(caplog)`: una tarea "Secreto" → `"Tareas en contexto=1" in caplog.text` y `"Secreto" not in caplog.text`.

- [ ] **Step 2: Ver que fallan** — `uv run pytest tests/test_agent.py -q`.

- [ ] **Step 3: Implementar** — Dentro del bucle de vueltas, antes de `responses.create`: `pending = await self._store.list(user_id)`; `instructions = build_instructions(now, pending)`; `logger.info("Tareas en contexto=%d", min(len(pending), MAX_TASKS_IN_CONTEXT))` solo en la vuelta 1 (para no repetir el log). `now` sigue siendo uno por mensaje.

- [ ] **Step 4: Ver que pasan** — `uv run pytest -q` → verde.

- [ ] **Step 5: Commit** — `Hito 9: el agente lee las tareas pendientes en cada vuelta`.

---

### Task 3: Medición "después", prueba real y documentación

**Files:**
- Modify: `docs/hitos/09-tareas-en-contexto.md`, `docs/conceptos/contexto-y-memoria.md`, `docs/ESTADO.md`

- [ ] **Step 1: Medir después** — mismos comandos de `token_lab`. Tabla antes/después en el diario (vueltas y tokens por tipo de mensaje y totales). Si un mensaje no baja de vueltas, apuntar qué hizo el modelo.

- [ ] **Step 2: Prueba real** — con OpenAI real y Postgres (script temporal como en el Hito 7, o WhatsApp si hay token): "¿qué tengo pendiente?" → `vuelta=1 tools=-`; "cambia la cooperativa a las 13" → `update_task` en la vuelta 1. Comprobar en `psql` que la tarea cambió.

- [ ] **Step 3: Documentación** — ficha de contexto: nueva pieza "tareas pendientes" en el diagrama, coste por tarea, por qué va al final. Diario del hito y `ESTADO.md` (Hito 9 hecho; siguiente: memoria a largo plazo).

- [ ] **Step 4: Commit** — `Hito 9: cierre (mediciones, prueba real y documentación)`.

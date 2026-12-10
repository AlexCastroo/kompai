# Hito 14: Herramientas del agente para los cuadrantes — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el modelo guarde, consulte y corrija los cuadrantes con 7 herramientas, guardando directamente y sin sumar nunca él.

**Architecture:** El almacén del Hito 13 gana tres métodos (`set_monthly_fee`, `delete_entry`, `month_view`) y los arreglos de la revisión. Las herramientas nuevas viven en `app/ai/cleaning_tools.py` con el mismo patrón que `tools.py` (esquema estricto + Pydantic + registro); `execute_tool` las despacha si recibe el almacén de cuadrantes. El `Agent` recibe un `cleanings` opcional: con él ofrece las 7 herramientas y añade a las instrucciones las reglas y un calendario del mes actual y el siguiente; sin él, todo queda como hoy.

**Tech Stack:** Python 3.13, OpenAI Responses (function calling estricto), Pydantic v2, SQLAlchemy 2 async, Alembic, pytest + anyio.

**Spec:** `docs/superpowers/specs/2026-12-10-herramientas-cuadrantes-design.md` (y el del Hito 13, `docs/superpowers/specs/2026-12-10-base-de-datos-cuadrantes-design.md`)

## Global Constraints

- Test primero. Código y nombres de herramientas en inglés; descripciones, mensajes y comentarios en español.
- **Guardar directamente** (sin confirmación), salvo altas de empleadas o edificios nuevos: el prompt dice preguntar antes.
- El modelo **nunca suma**: los totales salen de `month_view` / `monthly_totals`.
- Importes: `Decimal` de punta a punta. En la salida al modelo, como texto con 2 decimales (`"130.00"`); `json.dumps` no acepta `Decimal`.
- Mes en los argumentos: `"AAAA-MM"`; días: `"AAAA-MM-DD"`.
- Nunca registrar argumentos ni resultados (nombres, importes); solo nombre de herramienta y `ok`, como hoy.
- Sin almacén de cuadrantes (scripts `ask_ai`/`token_lab`, tests del agente de tareas): **mismas herramientas y mismo prompt que hoy**.
- Fuera: fotos, audios, PDF, Drive, editar en el sitio, renombrar, dar de baja, lista de nombres en el prompt.

## Review Focus

1. **"Maria" frente a "María"** (o "maria ", "MARÍA"): es la misma empleada; dar de alta "Maria" con "María" existente → "Ya existe". Tests en Task 1 (`test_names_ignore_accents`, `test_add_employee_rejects_same_name_without_accent`).
2. **Limpiezas de dos meses en una llamada** (el modelo mezcla el 31/01 y el 03/02): error claro, nada guardado. Test en Task 3 (`test_add_cleanings_rejects_mixed_months`).
3. **Borrar con el id de otra usuaria** o inexistente: "No existe", nada borrado. Test en Task 2 (`test_delete_entry_of_another_user_is_not_found`).
4. **Importe con decimales desde JSON** (`12.35`): llega exacto a la base (`Decimal("12.35")`). Test en Task 3 (`test_money_arguments_are_exact`).
5. **Agente sin almacén de cuadrantes:** ni herramientas ni reglas ni calendario de cuadrantes en la llamada (no encarece las de tareas). Test en Task 4 (`test_agent_without_cleanings_offers_only_task_tools`).

---

### Task 1: Arreglos del almacén (tildes, nombres vacíos, precio negativo, mensajes)

**Files:**
- Modify: `app/infrastructure/cleaning_store.py`, `app/infrastructure/db.py` (`BuildingRow`)
- Create: `migrations/versions/0004_building_price_not_negative.py` (`uv run alembic revision --autogenerate -m "building price not negative" --rev-id 0004`; autogenerate no detecta CHECK nuevos: escribir a mano `op.create_check_constraint` / `op.drop_constraint`)
- Test: `tests/test_cleaning_store.py`, `tests/test_cleaning_db.py`

**Interfaces:**
- Produces: `_key(name: str) -> str` = sin espacios al principio/final, en minúsculas y **sin tildes** (`unicodedata.normalize("NFKD", …)` quitando las marcas combinantes). Lo usan altas, `save_month` y (Task 2) `set_monthly_fee`.
- Produces: restricción `ck_buildings_default_price`: `default_price IS NULL OR default_price >= 0`.

- [ ] **Step 1: Tests que fallan:**
  - `test_names_ignore_accents` (store): con "Lucía" y "Martín Belda 32" dados de alta, `save_month` con la fila `("Martin Belda 32", "lucia")` (sin tildes) → se guarda (`result.cleanings == 1`).
  - `test_add_employee_rejects_same_name_without_accent`: con "María" dada de alta, `add_employee(ANA, "Maria")` → `InvalidCleaningData` "Ya existe".
  - `test_add_employee_rejects_empty_name`: `"   "` → `InvalidCleaningData("El nombre no puede estar vacío.")`; igual para `add_building`.
  - `test_negative_default_price_is_rejected`: `add_building(..., default_price=Decimal("-1"))` → `InvalidCleaningData` cuyo mensaje contiene "precio".
  - `test_invalid_building_pay_mode_has_clear_message`: `default_pay_mode="weekly"` → mensaje contiene "forma de pago".
  - `test_unknown_names_listed_once_ignoring_case`: filas con "Marta" y "marta" → `«Marta»` aparece 1 vez.
  - En `test_errors_do_not_log_personal_data`: añadir `caplog.set_level(logging.DEBUG)` al principio.
  - `test_building_price_check_exists` (db): `INSERT` directo con `default_price = -1` → `IntegrityError` con `ck_buildings_default_price`.
- [ ] **Step 2:** `uv run pytest tests/test_cleaning_store.py tests/test_cleaning_db.py -q` → fallan los nuevos.
- [ ] **Step 3:** Implementar: `_key` sin tildes; altas rechazan nombre vacío y usan `_flush(session, "Empleada")` / `"Edificio"`; `_CONSTRAINT_MESSAGES` añade `ck_buildings_default_pay_mode` ("forma de pago desconocida (hourly, fixed o monthly)"), `ck_buildings_default_price` ("el precio por defecto no puede ser negativo"), `uq_employees_user_name` / `uq_buildings_user_name` ("ya existe con ese nombre"); "No existen" deduplica por `(tipo, _key(nombre))`; `CheckConstraint` en `BuildingRow` + migración 0004.
- [ ] **Step 4:** `uv run alembic upgrade head`, `downgrade -1`, `upgrade head`; `uv run pytest -q` → todo verde.
- [ ] **Step 5: Commit** — `Hito 14: arreglos del almacén de cuadrantes (tildes, nombres vacíos, precio no negativo)`.

---

### Task 2: Almacén — cuota que se sustituye, borrar y vista del mes

**Files:**
- Modify: `app/domain/cleanings.py`, `app/infrastructure/cleaning_store.py`
- Test: `tests/test_cleaning_store.py`, `tests/test_cleaning_totals.py` (solo si hace falta)

**Interfaces:**
- Consumes: `_key` (Task 1).
- Produces (dominio):
  - `EntryKind = Literal["cleaning", "fee", "note"]`
  - `CleaningView(id, day, building: str, employee: str, pay_mode, hours, hourly_rate, amount, note)`
  - `FeeView(id, building: str, employee: str, amount)` · `NoteView(id, employee: str, text, amount)`
  - `MonthView(month: date, cleanings: list[CleaningView], fees: list[FeeView], notes: list[NoteView], totals: list[EmployeeTotal])`
- Produces (almacén):
  - `async set_monthly_fee(user_id, month: date, building: str, employee: str, amount: Decimal) -> tuple[MonthlyFee, Decimal | None]` — por **nombres**; si ya existe para ese mes/edificio/empleada, sustituye el importe y devuelve el anterior; si no, `None`. Nombres que no existen → mismo error "No existen…" que `save_month`.
  - `async delete_entry(user_id, kind: EntryKind, entry_id: int) -> bool` — `False` si no existe o es de otra usuaria.
  - `async month_view(user_id, month: date) -> MonthView` — limpiezas por (día, id), cuotas y notas por id, `totals = monthly_totals(...)`.

- [ ] **Step 1: Tests que fallan** (datos base de `test_cleaning_store.py`):
  - `test_set_monthly_fee_creates_then_replaces`: primera vez `(fee.amount, previous) == (Decimal("130.00"), None)`; segunda con 140 → `(Decimal("140.00"), Decimal("130.00"))` y una sola fila en `monthly_fees`.
  - `test_set_monthly_fee_unknown_names`: "Marta" → `InvalidCleaningData` "No existen".
  - `test_delete_entry_removes_cleaning`: guarda 1 limpieza, `delete_entry(ANA, "cleaning", 1)` → `True`; `cleanings(ANA, JAN) == []`.
  - `test_delete_entry_of_another_user_is_not_found`: limpieza de ANA, `delete_entry(LUIS, "cleaning", 1)` → `False`, sigue existiendo.
  - `test_month_view_has_names_ids_and_totals`: ejemplo de enero del spec del Hito 13 → `view.cleanings[0].building == "Calle Sol 4"` (8/01 antes que 14/01: orden por día), `view.fees[0].employee == "Lucía"`, `[t.total for t in view.totals] == [Decimal("122.00"), Decimal("130.00")]`.
- [ ] **Step 2:** `uv run pytest tests/test_cleaning_store.py -q` → fallan los nuevos.
- [ ] **Step 3:** Implementar (upsert con `select` + actualizar o insertar dentro de una transacción; vistas con `join` a `employees`/`buildings`).
- [ ] **Step 4:** `uv run pytest -q` → todo verde.
- [ ] **Step 5: Commit** — `Hito 14: cuota que se sustituye, borrar y vista del mes`.

---

### Task 3: Las 7 herramientas

**Files:**
- Create: `app/ai/cleaning_tools.py`
- Modify: `app/ai/tools.py` (`execute_tool`)
- Test: `tests/test_cleaning_tools.py` (contra Postgres, con `PostgresCleaningStore` real)

**Interfaces:**
- Consumes: almacén (Tasks 1–2).
- Produces: `CLEANING_TOOL_DEFINITIONS: list[dict]` (7 definiciones, `"strict": True`, todas las propiedades en `required`, opcionales con tipo `null`, `additionalProperties: False`) y `CLEANING_REGISTRY: dict[str, tuple[type[BaseModel], handler]]` con `handler(args, user_id, cleanings) -> dict`.
- Produces: `execute_tool(name, arguments, user_id, store, cleanings: PostgresCleaningStore | None = None) -> dict` — si `name` está en `CLEANING_REGISTRY` y `cleanings` no es `None`, lo valida y ejecuta igual que las de tareas; si `cleanings` es `None` → `"Herramienta desconocida: <name>"`. `InvalidCleaningData` → `{"ok": False, "error": str(exc)}` (no es "error interno" ni se registra).

Argumentos (nombres exactos) y resultados:

| Herramienta | Argumentos | Resultado ok |
|---|---|---|
| `add_employee` | `name` | `{"ok": true, "employee": "María"}` |
| `add_building` | `name`, `default_pay_mode` (`hourly`/`fixed`/`monthly`), `default_price` (number\|null), `schedule` (string\|null) | `{"ok": true, "building": "Calle Juanito"}` |
| `add_cleanings` | `rows`: lista (mín. 1) de `{day, building, employee, pay_mode\|null, hours\|null, hourly_rate\|null, amount\|null, note\|null}` | `{"ok": true, "saved": 5, "warnings": [...]}` |
| `set_monthly_fee` | `month`, `building`, `employee`, `amount` | `{"ok": true, "amount": "140.00", "previous": "130.00" \| null}` |
| `add_note` | `month`, `employee`, `text`, `amount` (number\|null) | `{"ok": true}` |
| `get_month` | `month` | `{"ok": true, "month": "2027-01", "cleanings": [...], "fees": [...], "notes": [...], "totals": [...]}` (cada elemento con `id` y nombres; importes como texto `"0.00"`; `totals` con `employee, hourly, fixed, fees, adjustments, total`) |
| `delete_entry` | `kind` (`cleaning`/`fee`/`note`), `id` | `{"ok": true}` o `{"ok": false, "error": "No existe ninguna limpieza con id 7"}` |

- `add_cleanings` y `add_note` usan `save_month`; el mes de `add_cleanings` es el de la primera fila; si alguna es de otro mes → `{"ok": false, "error": "Todas las limpiezas de una llamada deben ser del mismo mes: haz una llamada por mes."}` sin guardar nada.
- `month` se valida con Pydantic: `"AAAA-MM"` → `date(AAAA, MM, 1)`; otro formato → error de argumentos.
- Descripciones (copiar el sentido): `add_cleanings` "Guarda una o varias limpiezas de UN mes. Lo que no digas (forma de pago, precio) se toma del edificio."; `get_month` "Úsala para totales (nunca sumes tú), para ver ids antes de borrar y para responder qué hay apuntado."; `delete_entry` "Para corregir: borra y vuelve a añadir."; `add_employee`/`add_building` "Solo si la usuaria ha confirmado que es nueva."

- [ ] **Step 1: Tests que fallan** en `tests/test_cleaning_tools.py` (helper `call(name, args) = execute_tool(name, json.dumps(args), ANA, InMemoryTaskStore(), cleanings=store)`):
  - `test_cleaning_tool_definitions_are_strict`: las 7, cada una con `strict` y `required == list(properties)`.
  - `test_add_employee_and_building_tools`: ok y nombres devueltos.
  - `test_add_cleanings_saves_and_returns_warnings`: Lucía en Martín Belda los 4 jueves de enero → `saved == 4`, un aviso de cuota.
  - `test_add_cleanings_rejects_mixed_months`: 31/01 y 03/02 → `ok False`, mensaje "mismo mes", 0 limpiezas.
  - `test_money_arguments_are_exact`: fila con `hourly_rate: 12.35` → en `get_month`, `"hourly_rate": "12.35"`.
  - `test_set_monthly_fee_tool_reports_previous`: 130 y luego 140 → `previous == "130.00"`.
  - `test_get_month_returns_totals_as_text`: ejemplo de enero → totales `"122.00"` y `"130.00"`.
  - `test_delete_entry_tool`: borra id existente → ok; id 999 → `ok False` con "No existe".
  - `test_invalid_cleaning_data_is_returned_not_logged`: "No existen" llega en `error` y `caplog` (DEBUG) no contiene "Marta".
  - `test_cleaning_tools_unknown_without_store`: `execute_tool("get_month", ..., cleanings=None)` → "Herramienta desconocida".
- [ ] **Step 2:** `uv run pytest tests/test_cleaning_tools.py -q` → FALLAN.
- [ ] **Step 3:** Implementar `cleaning_tools.py` y el despacho en `execute_tool`.
- [ ] **Step 4:** `uv run pytest -q` → todo verde (los tests de `test_tools.py` no cambian).
- [ ] **Step 5: Commit** — `Hito 14: las 7 herramientas de los cuadrantes`.

---

### Task 4: Agente, instrucciones y calendario

**Files:**
- Modify: `app/ai/agent.py`, `app/ai/prompts.py`, `app/main.py`, `app/api/whatsapp_webhook.py` (`get_agent`)
- Test: `tests/test_prompts.py`, `tests/test_agent.py`

**Interfaces:**
- Consumes: `CLEANING_TOOL_DEFINITIONS`, `execute_tool(..., cleanings=)` (Task 3).
- Produces: `Agent(..., cleanings: PostgresCleaningStore | None = None)`; con él, `tools=TOOL_DEFINITIONS + CLEANING_TOOL_DEFINITIONS` y `execute_tool(..., cleanings=self._cleanings)`.
- Produces: `build_instructions(moment, pending, with_cleanings: bool = False) -> str`. Con `True` añade, **después** del prompt base y **antes** de las tareas: (1) las reglas de cuadrantes (texto fijo `CLEANING_RULES`) y (2) el calendario `calendar_section(moment)`.
- Produces: `calendar_section(moment: datetime) -> str`: una línea por mes (actual y siguiente), formato exacto `"<Mes> <año> — lunes: d, d · martes: … · domingo: …"` (mes con mayúscula inicial, días de `DAYS`).
- `main.py`: `app.state.cleaning_store = PostgresCleaningStore(sessions)`; `get_agent` lo pasa como `cleanings=`.

`CLEANING_RULES` debe decir (redacción libre, estas ideas):
- Gestionas también los cuadrantes de limpieza (empleadas, edificios, limpiezas, cuotas mensuales y notas/ajustes) con sus herramientas.
- Guarda directamente lo que te digan y responde con un resumen breve de lo guardado; si no dicen el mes, usa el actual y nómbralo.
- Antes de `add_employee` o `add_building`, pregunta si es nueva, salvo que lo haya dicho claramente.
- Para días de la semana ("todos los jueves") copia los días del calendario de abajo; no los calcules.
- Nunca sumes importes: usa `get_month`.
- Para corregir: `get_month` (ids) → `delete_entry` → vuelve a añadir.

- [ ] **Step 1: Tests que fallan:**
  - `test_prompts.py::test_calendar_section_current_and_next_month` (NOW = 2026-11-24): contiene `"Noviembre 2026 — lunes: 2, 9, 16, 23, 30"`, `"jueves: 5, 12, 19, 26"` y `"Diciembre 2026 — lunes: 7, 14, 21, 28"`, `"jueves: 3, 10, 17, 24, 31"`.
  - `test_calendar_crosses_year`: con 2026-12-10 → la segunda línea empieza por `"Enero 2027 — lunes: 4, 11, 18, 25"`.
  - `test_cleaning_rules_only_when_enabled`: `"get_month" in build_instructions(NOW, [], with_cleanings=True)` y `not in build_instructions(NOW, [])`.
  - `test_agent.py::test_agent_without_cleanings_offers_only_task_tools`: la llamada registrada por `ScriptedResponses` tiene `tools == TOOL_DEFINITIONS` y sus `instructions` no contienen "Noviembre 2026 —".
  - `test_agent.py::test_agent_with_cleanings_offers_cleaning_tools_and_runs_them`: con un `cleanings` falso (objeto con `month_view` async que devuelve un `MonthView` vacío) y guion: vuelta 1 pide `get_month {"month": "2026-11"}`, vuelta 2 texto → la llamada 1 incluye `"get_month"` entre los nombres de `tools`, y el `function_call_output` de la vuelta 2 tiene `"ok": true`.
- [ ] **Step 2:** `uv run pytest tests/test_prompts.py tests/test_agent.py -q` → fallan los nuevos.
- [ ] **Step 3:** Implementar prompts, agente y conexión en `main.py` / `get_agent`.
- [ ] **Step 4:** `uv run pytest -q` → todo verde.
- [ ] **Step 5: Commit** — `Hito 14: el agente usa las herramientas de los cuadrantes`.

---

### Task 5: Prueba real con OpenAI y documentación

**Files:**
- Modify: `scripts/ask_ai.py` (opción `--cuadrantes`: usa `PostgresCleaningStore` sobre la base de desarrollo `DATABASE_URL`; sin la opción, igual que hoy)
- Create: `docs/hitos/14-herramientas-cuadrantes.md` (formato de `docs/hitos/13-base-de-datos-cuadrantes.md`)
- Modify: `docs/ESTADO.md` (tabla de hitos, "Para retomar", número de tests)

- [ ] **Step 1:** Añadir `--cuadrantes` a `ask_ai` (sin test: script manual, como hoy).
- [ ] **Step 2: Prueba real** (Docker y `.env` con OpenAI): `uv run python -m scripts.ask_ai --cuadrantes` con, en orden: "Ha entrado María a trabajar", "Hay un edificio nuevo, Calle Juanito, se paga por mes", "María, asígnale Calle Juanito, todos los jueves, por 130 €/mes", "¿Cuánto cobra María este mes?", "Quita la limpieza del día 10", "¿Cuánto cobra María este mes?". Anotar en el diario del hito: herramientas llamadas, días guardados (deben ser los jueves del calendario), totales y tokens por mensaje. Si algo falla, ajustar descripciones o `CLEANING_RULES` (con su test si cambia comportamiento) y repetir.
- [ ] **Step 3:** Documentación: ficha del hito (problema, decisiones —A sin confirmación, 7 herramientas, calendario, tildes, `cleanings` opcional—, diario de la prueba real, cómo probar) y `ESTADO.md`.
- [ ] **Step 4:** `uv run pytest -q` → todo verde.
- [ ] **Step 5: Commit** — `Hito 14: prueba real y documentación`.

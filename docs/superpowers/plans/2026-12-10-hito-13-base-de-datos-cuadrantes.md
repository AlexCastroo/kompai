# Hito 13: Base de datos de los cuadrantes — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Crear las 5 tablas de los cuadrantes, un almacén que guarda un mes entero en una sola llamada usando nombres (no ids), y el cálculo exacto del total de cada empleada en un mes.

**Architecture:** Mismo patrón que los Hitos 6 y 7: filas SQLAlchemy en `app/infrastructure/db.py` (no salen de infraestructura), entidades de dominio (`dataclass`) en `app/domain/cleanings.py`, migración Alembic `0003` y un `PostgresCleaningStore` que devuelve siempre entidades de dominio. La coherencia la garantiza Postgres con `CHECK` y `UNIQUE`; el total lo calcula **una consulta SQL**, nunca el modelo.

**Tech Stack:** Python 3.13, SQLAlchemy 2 async + asyncpg, Alembic, pytest + anyio, PostgreSQL 17 (Docker).

**Spec:** `docs/superpowers/specs/2026-12-10-base-de-datos-cuadrantes-design.md` (incluida la sección "Cómo lo usa el modelo")

## Global Constraints

- **Simplicidad ante todo** (petición de la usuaria). Nada de índices extra, ni sustituciones automáticas, ni creación automática de nombres.
- Test primero. Código en inglés; comentarios y mensajes de error en español.
- Importes y horas: `Numeric`, **nunca `float`** (`Numeric(10, 2)` euros, `Numeric(5, 2)` horas). En Python, `Decimal`.
- Formas de pago: `hourly` (hora), `fixed` (cerrado), `monthly` (mes).
  - `hourly` → `hours` y `hourly_rate` obligatorios, `amount` vacío.
  - `fixed` → `amount` obligatorio, `hours` y `hourly_rate` vacíos.
  - `monthly` → `hours`, `hourly_rate` y `amount` vacíos (el dinero va en `monthly_fees`).
- Un mes se guarda como `Date` del **día 1** (`CHECK` en la base).
- Todas las tablas llevan `user_id` (número de WhatsApp de la dueña de los datos), como `tasks` y `messages`. *(Decisión del asistente.)*
- Nunca registrar en el log nombres, direcciones ni importes (`hide_parameters=True` ya está en el engine; los mensajes de error no incluyen valores salvo el número de fila y el nombre que falta, que van al modelo, no al log).
- Solo almacén de Postgres, sin versión en memoria. *(Decisión del asistente: el total es SQL; duplicarlo en Python no aporta.)*
- Fuera de este hito: herramientas del agente (`guardar_limpiezas` y demás), editar/borrar, PDF, Drive, fotos, audios.

## Mapa de nombres (spec → código)

| Spec | Tabla | Entidad |
|---|---|---|
| Empleados | `employees` (id, user_id, name) | `Employee` |
| Edificios | `buildings` (id, user_id, name, schedule?, default_pay_mode, default_price?) | `Building` |
| Limpiezas | `cleanings` (id, user_id, day, building_id, employee_id, pay_mode, hours?, hourly_rate?, amount?, note?) | `Cleaning` |
| CuotasMensuales | `monthly_fees` (id, user_id, month, building_id, employee_id, amount) | `MonthlyFee` |
| Notas | `employee_notes` (id, user_id, employee_id, month, text, amount?) | `EmployeeNote` |

## Review Focus

1. **Fecha fuera del mes** (el modelo lee "07/02" en un cuadrante de enero): el guardado falla con el número de fila. Test en Task 2 (`test_day_outside_month_is_rejected`).
2. **Mayúsculas y espacios en los nombres** ("lucía ", "MARTÍN BELDA 32"): encuentran a "Lucía" y "Martín Belda 32". Test en Task 2 (`test_names_ignore_case_and_spaces`). *(Las tildes, "Lucia" sin tilde, NO se igualan en este hito: lo resolverá la confirmación con la madre.)*
3. **Una fila mala en un mes de 20:** no se guarda ninguna. Test en Task 2 (`test_one_bad_row_saves_nothing`).
4. **Límite de mes en el total:** una limpieza del 31/01 cuenta en enero y una del 01/02 en febrero. Test en Task 3 (`test_month_boundaries`).
5. **Redondeo:** 2,5 h × 12,35 €/h = 30,875 → `ROUND(hours * hourly_rate, 2)` por limpieza → 30,88. Test en Task 3 (`test_hourly_amount_is_rounded_per_cleaning`).

---

### Task 1: Tablas, restricciones y migración 0003

**Files:**
- Create: `app/domain/cleanings.py`
- Modify: `app/infrastructure/db.py` (5 clases `*Row`)
- Create: `migrations/versions/0003_create_cleaning_tables.py` (`uv run alembic revision --autogenerate -m "create cleaning tables" --rev-id 0003`, revisada a mano)
- Test: `tests/test_cleaning_db.py`

**Interfaces:**
- Produces (`app/domain/cleanings.py`):
  - `PayMode = Literal["hourly", "fixed", "monthly"]`
  - Entidades (salida): `Employee(id, name)`, `Building(id, name, default_pay_mode, schedule=None, default_price=None)`, `Cleaning(id, day, building_id, employee_id, pay_mode, hours=None, hourly_rate=None, amount=None, note=None)`, `MonthlyFee(id, month, building_id, employee_id, amount)`, `EmployeeNote(id, employee_id, month, text, amount=None)`, `EmployeeTotal(employee_id, name, hourly, fixed, fees, adjustments, total)` — importes y horas `Decimal`, fechas `date`.
  - `class InvalidCleaningData(ValueError)`: mensaje en español, pensado para que lo lea el modelo.
- Produces (`db.py`): `EmployeeRow`, `BuildingRow`, `CleaningRow`, `MonthlyFeeRow`, `EmployeeNoteRow`.

Restricciones (nombres exactos; **sin índices extra**):
- `uq_employees_user_name` (user_id, name) · `uq_buildings_user_name` (user_id, name)
- `ck_buildings_default_pay_mode` y `ck_cleanings_pay_mode`: valor en ('hourly', 'fixed', 'monthly')
- `ck_cleanings_pay_fields`: las tres combinaciones de Global Constraints
- `ck_cleanings_positive`: `hours > 0`, `hourly_rate >= 0`, `amount >= 0` (cuando no son NULL)
- `uq_cleanings_day_building_employee` (day, building_id, employee_id)
- `uq_monthly_fees_month_building_employee` (month, building_id, employee_id) · `ck_monthly_fees_amount` (amount >= 0)
- `ck_monthly_fees_first_day` y `ck_employee_notes_first_day`: `EXTRACT(DAY FROM month) = 1`
- `employee_notes.amount` puede ser negativo (ajustes).
- Claves ajenas sin `ondelete` (Postgres ya impide por defecto borrar una empleada o edificio con historial).

- [ ] **Step 1: Tests que fallan** en `tests/test_cleaning_db.py` (con `pg_url`; fixture que hace `TRUNCATE employees, buildings, cleanings, monthly_fees, employee_notes RESTART IDENTITY CASCADE`), insertando con SQL directo:
  - `test_migration_creates_cleaning_tables`: las 5 tablas existen con exactamente las columnas del mapa de nombres.
  - `test_hourly_cleaning_requires_hours_and_rate`: `hourly` sin `hours` → `IntegrityError` que nombra `ck_cleanings_pay_fields`.
  - `test_fixed_cleaning_rejects_hours`: `fixed` con `amount=30` y `hours=2` → `IntegrityError`.
  - `test_monthly_cleaning_has_no_money`: `monthly` con `amount=130` → `IntegrityError`; sin dinero → se inserta.
  - `test_month_must_be_first_day`: cuota con `month=2027-01-15` → `IntegrityError`.
  - `test_cannot_delete_employee_with_cleanings`: `DELETE FROM employees` con limpiezas → `IntegrityError`.
- [ ] **Step 2:** `uv run pytest tests/test_cleaning_db.py -v` → FALLAN (no existen las tablas).
- [ ] **Step 3:** Dominio, filas en `db.py` y migración `0003` (autogenerate + añadir a mano los `CHECK` que falten, como en `0002`). `downgrade()` borra las tablas en orden inverso.
- [ ] **Step 4:** En la base de desarrollo: `uv run alembic upgrade head`, `uv run alembic downgrade -1`, `uv run alembic upgrade head` (se deshace limpia). `uv run pytest` → todo en verde (los 124 anteriores incluidos).
- [ ] **Step 5: Commit** — `Hito 13: tablas de los cuadrantes (migración 0003)`.

---

### Task 2: Almacén — alta de nombres y guardado de un mes en bloque

**Files:**
- Modify: `app/domain/cleanings.py` (entradas)
- Create: `app/infrastructure/cleaning_store.py`
- Test: `tests/test_cleaning_store.py`

**Interfaces:**
- Consumes: Task 1.
- Produces (`app/domain/cleanings.py`), entradas que escribirá el modelo (por **nombre**):
  - `CleaningInput(day: date, building: str, employee: str, pay_mode: PayMode | None = None, hours: Decimal | None = None, hourly_rate: Decimal | None = None, amount: Decimal | None = None, note: str | None = None)`
  - `FeeInput(building: str, employee: str, amount: Decimal)`
  - `NoteInput(employee: str, text: str, amount: Decimal | None = None)`
  - `SaveResult(cleanings: int, fees: int, notes: int, warnings: list[str])`
- Produces: `PostgresCleaningStore(sessions: async_sessionmaker[AsyncSession])` con:
  - `async add_employee(user_id: str, name: str) -> Employee`
  - `async add_building(user_id: str, name: str, default_pay_mode: PayMode, schedule: str | None = None, default_price: Decimal | None = None) -> Building`
  - `async save_month(user_id: str, month: date, cleanings: list[CleaningInput], fees: list[FeeInput] = [], notes: list[NoteInput] = []) -> SaveResult` *(usar `None` y `or []` en la firma real)*

`add_employee` / `add_building` guardan el nombre sin espacios al principio/final y rechazan (`InvalidCleaningData("Ya existe la empleada «Lucía»")`) uno que ya exista sin distinguir mayúsculas. Test: `test_add_employee_rejects_same_name_other_case` ("lucía" con "Lucía" ya dada de alta).

Comportamiento de `save_month` (todo en **una transacción**: o se guarda todo o nada):
- `month` que no sea día 1 → `InvalidCleaningData`.
- **Nombres:** se buscan entre los de `user_id` sin distinguir mayúsculas y sin espacios al principio/final (`lower(trim(name))`). Si falta alguno, error con **todos** los que faltan, sin repetir: `"No existen: empleada «Ana», edificio «Calle Luna 3». Pregunta si hay que darlos de alta."`. Los nombres de otra usuaria cuentan como inexistentes.
- **Valores por defecto del edificio**, solo para lo que la fila no diga:
  - `pay_mode` vacío → `default_pay_mode` del edificio.
  - `hourly` sin `hourly_rate` → `default_price`; `fixed` sin `amount` → `default_price`.
  - Si hace falta `default_price` y el edificio no tiene → error de esa fila.
- **Fila mala** (día fuera del mes, forma de pago incoherente, duplicado): `InvalidCleaningData("Fila 3: …")` (fila contada desde 1 en `cleanings`; en cuotas y notas, `"Cuota 2: …"` / `"Nota 1: …"`). Los `IntegrityError` de Postgres se traducen a ese formato según el nombre de la restricción; nunca se registran los valores.
- **Aviso (no error):** si una empleada tiene limpiezas `monthly` en un edificio ese mes y no hay cuota para ella y ese edificio (ni en `fees` ni ya guardada), se añade a `warnings`: `"Lucía tiene limpiezas mensuales en «Martín Belda 32» sin cuota."`.
- Guardar el mismo mes dos veces: los duplicados fallan (restricciones `UNIQUE`); sustituir es cosa del hito de edición.

- [ ] **Step 1: Tests que fallan** en `tests/test_cleaning_store.py` (fixture como Task 1; `ANA = "34600000001"`, `LUIS = "34600000002"`; `JAN = date(2027, 1, 1)`; datos base: empleadas Lucía y Ana, edificios "Martín Belda 32" (`monthly`, 130) y "Calle Sol 4" (`hourly`, 12)):
  - `test_add_employee_and_building`: ids 1; `default_price == Decimal("130.00")`.
  - `test_save_month_uses_building_defaults`: fila `(07/01, "Calle Sol 4", "Ana", hours=3)` → `Cleaning` con `pay_mode="hourly"`, `hourly_rate=Decimal("12.00")`; fila de Martín Belda sin nada → `pay_mode="monthly"`.
  - `test_row_overrides_building_defaults`: fila de Calle Sol con `pay_mode="fixed", amount=40` → se guarda `fixed` 40.
  - `test_names_ignore_case_and_spaces`: `"lucía "`, `"MARTÍN BELDA 32"` → se guarda.
  - `test_unknown_names_are_listed`: "Marta" y "Calle Luna 3" → `InvalidCleaningData` cuyo mensaje contiene `«Marta»` y `«Calle Luna 3»`; no se guarda nada.
  - `test_cannot_use_another_users_building`: edificio solo de LUIS en un mes de ANA → error "No existen".
  - `test_day_outside_month_is_rejected`: `date(2027, 2, 7)` en enero → mensaje empieza por `"Fila 1:"`.
  - `test_one_bad_row_saves_nothing`: 2 filas buenas + 1 duplicada → error y `SELECT count(*) FROM cleanings` = 0.
  - `test_two_employees_same_cleaning`: Lucía y Ana el mismo día y edificio → `SaveResult.cleanings == 2`.
  - `test_missing_fee_is_a_warning`: limpiezas `monthly` de Lucía sin cuota → se guardan y `warnings == ["Lucía tiene limpiezas mensuales en «Martín Belda 32» sin cuota."]`; con `FeeInput("Martín Belda 32", "Lucía", 130)` → `warnings == []`.
  - `test_errors_do_not_log_personal_data`: tras un duplicado, ni el nombre ni el número aparecen en `caplog.text`.
- [ ] **Step 2:** `uv run pytest tests/test_cleaning_store.py -v` → FALLAN.
- [ ] **Step 3:** Implementar `PostgresCleaningStore` (una sesión por operación, funciones `_to_*` para pasar de fila a entidad, como `task_store.py`; en `save_month`, buscar todos los nombres con una consulta por tabla antes de insertar).
- [ ] **Step 4:** `uv run pytest` → todo en verde.
- [ ] **Step 5: Commit** — `Hito 13: almacén de los cuadrantes (guardado de un mes en bloque)`.

---

### Task 3: Total de cada empleada en un mes

**Files:**
- Modify: `app/infrastructure/cleaning_store.py`
- Test: `tests/test_cleaning_totals.py`

**Interfaces:**
- Consumes: Tasks 1–2 (los tests preparan los datos con `save_month`).
- Produces: `async monthly_totals(user_id: str, month: date) -> list[EmployeeTotal]` — una entrada por **cada** empleada de la usuaria (también las que no tienen nada ese mes, con 0), ordenadas por nombre; `month` no día 1 → `InvalidCleaningData`.

Cálculo (una consulta SQL: subconsultas agregadas por empleada unidas a `employees` con `LEFT JOIN` y `COALESCE(..., 0)`):
```
hourly      = Σ ROUND(hours × hourly_rate, 2)   limpiezas 'hourly'  con day en [month, month + 1 mes)
fixed       = Σ amount                          limpiezas 'fixed'   con day en [month, month + 1 mes)
fees        = Σ amount                          monthly_fees        con ese month
adjustments = Σ amount (NULL no cuenta)          employee_notes      con ese month
total       = hourly + fixed + fees + adjustments
```

- [ ] **Step 1: Tests que fallan** en `tests/test_cleaning_totals.py`:
  - `test_january_example_from_spec`: el ejemplo del spec (Lucía: 4 limpiezas en Martín Belda 32 los días 7, 14, 21 y 28 + cuota 130 + nota sin importe; Ana: Calle Sol 4 el 8, 15 y 22 con 3, 3 y 2,5 h + nota "Cristales extra" +20) → Ana: `hourly=102.00, adjustments=20.00, total=122.00`; Lucía: `fees=130.00, total=130.00`; nombres en orden `["Ana", "Lucía"]`.
  - `test_fixed_cleanings_are_summed`: dos `fixed` de 30 → `fixed == Decimal("60.00")`.
  - `test_negative_adjustment_reduces_total`: cuota 130 + nota −40 → `total == Decimal("90.00")`.
  - `test_month_boundaries`: `fixed` 30 el 31/01 (guardado en enero) y 50 el 01/02 (en febrero) → enero 30, febrero 50.
  - `test_employee_without_activity_has_zero_total`: empleada sin nada → todos los campos `== Decimal("0")`.
  - `test_hourly_amount_is_rounded_per_cleaning`: 2,5 h × 12,35 → `hourly == Decimal("30.88")`.
  - `test_totals_ignore_other_users`: los datos de LUIS no aparecen en los totales de ANA.
- [ ] **Step 2:** `uv run pytest tests/test_cleaning_totals.py -v` → FALLAN.
- [ ] **Step 3:** Implementar `monthly_totals`.
- [ ] **Step 4:** `uv run pytest` → todo en verde.
- [ ] **Step 5: Commit** — `Hito 13: total mensual de cada empleada`.

---

### Task 4: Documentación del hito

**Files:**
- Create: `docs/hitos/13-base-de-datos-cuadrantes.md` (formato de `docs/hitos/07-historial-postgresql.md`: estado, problema, conceptos, alcance, decisiones, cómo probar)
- Modify: `docs/ESTADO.md` ("Para retomar": hito hecho; siguiente = herramienta `guardar_limpiezas` y demás sobre `save_month`/`monthly_totals`; número de tests)
- Modify: `docs/conceptos/bases-de-datos-y-sql.md` (claves ajenas, `CHECK` y `UNIQUE`, `Numeric` frente a `float`, transacción "todo o nada" en un guardado en bloque, `LEFT JOIN` + `COALESCE`)

- [ ] **Step 1:** Escribir los tres documentos. En el del hito, una tabla "decisiones del asistente": `user_id` en todas las tablas, solo almacén Postgres, redondeo por limpieza, nombres sin distinguir mayúsculas (tildes no), cuota que falta = aviso y no error.
- [ ] **Step 2:** `uv run pytest` → todo en verde.
- [ ] **Step 3: Commit** — `Hito 13: documentación`.

# Horas extra y otros trabajos — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Guardar otros trabajos y horas extra con fecha, motivo, (horas) e importe; el agente los gestiona, suman al total y salen en su tabla del PDF.

**Architecture:** Tabla `extra_work` (migración 0006) en el almacén de cuadrantes (`PostgresCleaningStore`). Herramienta `add_extra_work`; `get_month`/`delete_entry` los incluyen. `build_cuadrante` los reparte en «Otros trabajos» y la nueva lista `overtime` de la plantilla.

**Tech Stack:** SQLAlchemy async + Alembic, Pydantic (args de herramientas), Jinja2 + Playwright (PDF).

**Spec:** `docs/superpowers/specs/2026-12-13-horas-extra-y-otros-trabajos-design.md`

## Global Constraints

- `kind` ∈ {`other`, `overtime`}; `overtime` ⇒ `hours` > 0 obligatorio; `other` ⇒ `hours` NULL (CHECK en la base). `amount` ≥ 0. `description` texto no vacío (máx. 200), libre (no exige edificio dado de alta).
- El importe lo da la usuaria: nada se calcula con las horas.
- `total = hourly + fixed + fees + adjustments + extras`.
- Las notas con importe siguen sumando y saliendo en «Otros trabajos» (sin fecha, después de los trabajos con fecha).
- Fecha en el PDF `dd/mm`; horas `2,5 h` (coma decimal, sin ceros sobrantes).
- Todo en `Decimal`; nunca float.

## Review Focus

1. Llamada con varios elementos y uno de una empleada inexistente → no se guarda ninguno.
2. Elementos de meses distintos en una llamada → error claro (una llamada por mes), como `add_cleanings`.
3. Hora extra sin horas / otro trabajo con horas → error de validación claro antes de llegar a la base.
4. Borrar un extra de otra cuenta por id → no existe (filtrado por `user_id`).
5. Plantilla ya guardada en producción sin tabla de horas extra → el script de actualización la migra como versión nueva, o avisa y no toca si no encuentra el bloque original.

---

### Task 1: Tabla y almacén

**Files:**
- Create: `migrations/versions/0006_create_extra_work.py`
- Modify: `app/infrastructure/db.py` (`ExtraWorkRow`), `app/domain/cleanings.py`, `app/infrastructure/cleaning_store.py`, `scripts/rename_account.py` (`TABLES` + `"extra_work"`)
- Test: `tests/test_cleaning_store.py`, `tests/test_cleaning_totals.py` (añadir `extra_work` al TRUNCATE de los fixtures que lo necesiten), `tests/test_cleaning_db.py` (CHECKs)

**Interfaces:**
- Produces (dominio, `app/domain/cleanings.py`):
  - `ExtraKind = Literal["other", "overtime"]`; `EntryKind` gana `"extra"`.
  - `@dataclass ExtraWorkInput(employee: str, day: date, kind: ExtraKind, description: str, hours: Decimal | None, amount: Decimal)`
  - `@dataclass ExtraWorkView(id: int, employee: str, day: date, kind: ExtraKind, description: str, hours: Decimal | None, amount: Decimal)`
  - `MonthView.extras: list[ExtraWorkView]` (orden: día, id); `EmployeeTotal.extras: Decimal`.
- Produces (almacén): `PostgresCleaningStore.add_extra_work(user_id: str, month: date, items: list[ExtraWorkInput]) -> int` (filas guardadas; una transacción; `InvalidCleaningData` si una empleada no existe o un día no es de `month`). `delete_entry(user_id, "extra", id)` devuelve p. ej. `"Hora extra de Lucía el 12/01: Martín Belda 32 (2,5 h, 30,00 €)"`.

- [ ] **Step 1: Tests que fallan** (Postgres)

```python
async def test_extra_work_is_saved_and_counted(store):
    saved = await store.add_extra_work(ANA, JAN, [
        ExtraWorkInput("Lucía", date(2027, 1, 12), "overtime", "Martín Belda 32", Decimal("2.5"), Decimal("30")),
        ExtraWorkInput("Lucía", date(2027, 1, 20), "other", "Cristales del portal", None, Decimal("45")),
    ])
    view = await store.month_view(ANA, JAN)
    assert saved == 2 and [e.kind for e in view.extras] == ["overtime", "other"]
    lucia = next(t for t in view.totals if t.name == "Lucía")
    assert lucia.extras == Decimal("75.00") and lucia.total == Decimal("75.00")

async def test_extra_work_unknown_employee_saves_nothing(store):        # Review Focus 1
    with pytest.raises(InvalidCleaningData, match="Nadia"): ...  # 1 válido + 1 de "Nadia"
    assert (await store.month_view(ANA, JAN)).extras == []

async def test_extra_work_day_outside_month_is_rejected(store): ...     # febrero con month=JAN
async def test_delete_extra_says_what_and_respects_account(store):     # Review Focus 4
    # LUIS no puede borrar el de ANA (None); ANA sí, con la frase descriptiva
async def test_db_rejects_overtime_without_hours_and_other_with_hours(engine): ...  # IntegrityError
```

- [ ] **Step 2:** `uv run pytest tests/test_cleaning_store.py -q -k extra` → FAIL.
- [ ] **Step 3:** Implementa modelo, migración 0006 (CHECK `ck_extra_work_kind`, `ck_extra_work_hours`, `ck_extra_work_amount`; índice `user_id, day`), dominio, almacén (subconsulta de suma en `monthly_totals` como las demás), `_describe` para `"extra"`, `TABLES` de `rename_account`.
- [ ] **Step 4:** `uv run alembic upgrade head` (base de desarrollo) y `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Horas extra: tabla extra_work y almacén`

---

### Task 2: Herramientas del agente

**Files:**
- Modify: `app/ai/cleaning_tools.py`, `app/ai/prompts.py` (`CLEANING_RULES`)
- Test: `tests/test_cleaning_tools.py`, `tests/test_prompts.py`

**Interfaces:**
- Consumes: `add_extra_work`, `ExtraWorkInput`, `MonthView.extras`, `EmployeeTotal.extras` (Task 1).
- Produces: herramienta `add_extra_work` `{month, items: [{employee, day, kind, description, hours, amount}]}` (strict; `hours` number|null). Args Pydantic: `AddExtraWorkArgs(month: Month, items: list[ExtraItem] (1..30))`; `ExtraItem` valida `overtime` ⇒ `hours > 0`, `other` ⇒ `hours is None`, `amount ≥ 0`, `description` 1..200. Respuesta `{"ok": True, "saved": n}`. `get_month` añade `"extras": [{id, employee, day, kind, description, hours, amount}]` y `totals[].extras`. `delete_entry.kind` enum + `"extra"`; `_KIND_NAMES["extra"] = "ningún trabajo extra"`.
- Regla en `CLEANING_RULES` (texto fijo): «Horas extra y otros trabajos (fecha, edificio o motivo, importe; en horas extra también las horas) → add_extra_work; el importe lo dice la usuaria (si falta, pregúntalo; no lo calcules con las horas). Un ajuste del mes sin fecha (plus o descuento) → add_note.»

- [ ] **Step 1: Tests que fallan**

```python
async def test_add_extra_work_tool_saves(store): ...                      # execute_tool → {"ok": True, "saved": 2}
async def test_add_extra_work_rejects_mixed_months(store): ...            # Review Focus 2: ok False, "una llamada por mes"
@pytest.mark.parametrize("item", [overtime_without_hours, other_with_hours])
async def test_add_extra_work_validates_hours(store, item): ...           # Review Focus 3: ok False, sin guardar
async def test_get_month_lists_extras_with_ids_and_totals(store): ...
async def test_delete_entry_accepts_extra(store): ...
def test_extra_tool_is_strict_and_offered(): ...                          # nombre en CLEANING_TOOL_DEFINITIONS, required = properties
def test_rules_mention_add_extra_work(): assert "add_extra_work" in build_instructions(NOW, [], with_cleanings=True)
```

- [ ] **Step 2:** `uv run pytest tests/test_cleaning_tools.py tests/test_prompts.py -q` → FAIL.
- [ ] **Step 3:** Implementa.
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Horas extra: herramienta add_extra_work y get_month/delete_entry`

---

### Task 3: PDF

**Files:**
- Modify: `app/domain/cuadrante.py`, `app/application/cuadrante_data.py`, `templates/cuadrante.html.j2`, `app/infrastructure/pdf_render.py` (`validate_template`)
- Test: `tests/test_cuadrante_data.py`, `tests/test_pdf_render.py`

**Interfaces:**
- Consumes: `MonthView.extras` (Task 1).
- Produces: `@dataclass(frozen=True) OvertimeRow(date: str, description: str, hours: str, amount: str)`; `CuadranteData.overtime: list[OvertimeRow]`. `others` = extras `other` de la empleada (fecha `dd/mm`, descripción, importe) + notas con importe (fecha `""`), en ese orden. `overtime` = extras `overtime` (fecha `dd/mm`, motivo, horas `"2,5 h"`, importe), por fecha. Tabla de 4 columnas (decisión de la usuaria): FECHA · MOTIVO / LIMPIEZA · HORAS · IMPORTE. Plantilla: `overtime_rows = max(len(overtime), 1)`; `plan_height = 122 - (other_rows - 1 + overtime_rows - 1) * small_row`. `sample_cuadrante` trae 2 horas extra; `validate_template` exige el texto de la primera (`"las horas extra"`).

- [ ] **Step 1: Tests que fallan**

```python
def test_others_have_dated_jobs_first_then_adjustments(): ...   # ["12/01", "20/01", ""] y descripciones
def test_overtime_rows_show_date_reason_hours_and_amount():
    assert data.overtime == [OvertimeRow("12/01", "Martín Belda 32", "2,5 h", "30,00")]
def test_hours_format(): assert format_hours(Decimal("2.50")) == "2,5 h" and format_hours(Decimal("3")) == "3 h"
def test_total_includes_extras(): ...                            # total del CuadranteData = totals.total
async def test_template_shows_overtime(): ...                    # render_html con 2 horas extra → ambas en el HTML
async def test_template_without_overtime_table_is_rejected(): ...  # validate_template → TemplateInvalid "las horas extra"
async def test_repo_template_with_full_sample_fits_one_page(): ...  # ya existe: debe seguir pasando
```

- [ ] **Step 2:** `uv run pytest tests/test_cuadrante_data.py tests/test_pdf_render.py -q` → FAIL.
- [ ] **Step 3:** Implementa (`format_hours` en `cuadrante_data.py`).
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Horas extra: tablas de otros trabajos y horas extra en el PDF`

---

### Task 4: Plantillas ya guardadas, prueba real y documentación

**Files:**
- Create: `scripts/upgrade_template.py`, `docs/hitos/18-horas-extra.md`
- Modify: `deploy/README.md` (paso tras desplegar), `docs/ESTADO.md`
- Test: `tests/test_upgrade_template.py`

**Interfaces:**
- Consumes: `PostgresTemplateStore.current/save`, `validate_template` (Task 3).
- Produces: `async upgrade_template(templates, user_id: str, apply: bool) -> str` — devuelve `"sin versiones"` (usa la del repositorio: nada que hacer), `"ya actualizada"` (contiene `overtime`), `"actualizada"` (sustituye el bloque `<tbody>` vacío de HORAS EXTRA por el bucle de la plantilla del repositorio, valida y guarda versión con nota `"Tabla de horas extra"`) o `"no encontrado"` (el bloque original fue editado: no toca nada). CLI: `python -m scripts.upgrade_template [--yes]` recorre las cuentas con versiones guardadas (`SELECT DISTINCT user_id FROM cuadrante_templates`).

- [ ] **Step 1: Tests que fallan** (Postgres, Review Focus 5): sin versiones → `"sin versiones"`; versión = plantilla antigua → `"actualizada"` y `current()` tiene `overtime`; ejecutar dos veces → `"ya actualizada"`; versión con el bloque cambiado → `"no encontrado"` y nada guardado; `apply=False` no guarda.
- [ ] **Step 2:** `uv run pytest tests/test_upgrade_template.py -q` → FAIL.
- [ ] **Step 3:** Implementa; README: tras `deploy.sh`, `kc run --rm app python -m scripts.upgrade_template` y luego con `--yes`.
- [ ] **Step 4:** Prueba real: `ask_ai --cuadrantes` en la base de desarrollo («Lucía hizo 2,5 horas extra el 12 en Martín Belda 32, 30 euros; y el 20 limpió cristales del portal, 45») → `get_month` los muestra y suman; PDF local (`render_html` + `html_to_pdf` a un archivo del scratchpad) con las dos tablas rellenas. Limpia los datos de prueba.
- [ ] **Step 5:** Docs; `uv run pytest -q` → PASS.
- [ ] **Step 6: Commit** — `Horas extra: actualizar plantillas guardadas, prueba real y documentación`

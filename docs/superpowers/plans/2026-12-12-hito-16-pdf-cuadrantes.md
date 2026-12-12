# Hito 16: PDF de los cuadrantes con plantilla editable — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kompai genera el PDF del cuadrante de una empleada y un mes con la plantilla de la usuaria, lo sube a Drive, y puede editar (y deshacer) esa plantilla.

**Architecture:** Datos del mes (Postgres, `month_view`) → `CuadranteData` (código puro, importes formateados) → plantilla Jinja2 (versión vigente en Postgres) → HTML → Chromium headless (Playwright) → PDF → `McpDrive.upload` en `Kompai/<Mes Año>/`. Cuatro herramientas del agente; toda edición de plantilla se valida (compila, rellena un ejemplo lleno, cabe en 1 página) antes de guardarse.

**Tech Stack:** Python 3.13, Jinja2 3.1 (ya instalado con fastapi[standard]), Playwright (nuevo, aprobado) + Chromium, SQLAlchemy async + Alembic, mcp (Hito 15).

**Spec:** `docs/superpowers/specs/2026-12-12-pdf-cuadrantes-design.md`

## Global Constraints

- Los importes los calcula el código (Decimal), nunca el modelo; formato español `1.234,50`.
- Una página A4 por empleada y mes; días LUNES…VIERNES con hasta 6 filas de edificio bien delimitadas; más de 6 → filas más bajas, misma altura de bloque.
- IMPORTE de una fila = total del mes de ese edificio (cuota mensual si va por cuota; si no, suma de sus limpiezas), **solo en la primera fila donde aparece**; en las siguientes `*` y nota al pie `* ya contado en otro día`.
- V/SEM. = número de días distintos de la semana en que esa empleada limpia ese edificio en el mes.
- Observaciones y Horas extra: vacías. Otros trabajos: notas de la empleada con importe.
- El logo nunca llega al modelo: va aparte (`templates/logo.png`) y se inyecta como `logo` al renderizar.
- Chromium sin red: solo se permiten URLs `data:`.
- Nada de nombres, contenidos ni HTML en los logs.
- Dependencia nueva solo `playwright`.

## Review Focus

1. Empleada sin nada en ese mes → mensaje claro, ningún PDF vacío subido.
2. Limpiezas en sábado o domingo → aparecen (bloque SÁBADO/DOMINGO solo si las hay), no se pierden.
3. Nombres con `<`, `&` o comillas ("Sol & Luna") → escapados, el PDF no se rompe.
4. Edición que rompe Jinja2 o borra el total o desborda a 2 páginas → rechazada; la versión anterior sigue vigente.
5. Regenerar el PDF del mismo mes → el anterior va a la Papelera de Kompai; no hay dos con el mismo nombre.

---

### Task 1: Datos del cuadrante (puro)

**Files:**
- Create: `app/domain/cuadrante.py`, `app/application/cuadrante_data.py`
- Test: `tests/test_cuadrante_data.py`

**Interfaces:**
- Consumes: `MonthView`, `CleaningView`, `FeeView`, `NoteView`, `EmployeeTotal`, `InvalidCleaningData` de `app/domain/cleanings.py`.
- Produces (en `app/domain/cuadrante.py`):
  - `@dataclass(frozen=True) PlanRow(building: str, task: str, per_week: int, amount: str)` — `amount` es `"160,00"` o `"*"`.
  - `@dataclass(frozen=True) PlanDay(name: str, rows: list[PlanRow])` — `name` en mayúsculas con tilde (`"MIÉRCOLES"`).
  - `@dataclass(frozen=True) OtherJob(date: str, description: str, amount: str)`.
  - `@dataclass(frozen=True) CuadranteData(month_name: str, year: int, employee: str, days: list[PlanDay], cleanings_amount: str, others: list[OtherJob], total: str, has_repeated: bool)`.
  - `class TemplateInvalid(ValueError)` (mensaje en español para el modelo).
- Produces (en `app/application/cuadrante_data.py`): `format_eur(value: Decimal) -> str`, `build_cuadrante(view: MonthView, employee: str) -> CuadranteData`, `sample_cuadrante() -> CuadranteData`.

- [ ] **Step 1: Tests que fallan**

```python
def test_format_eur():
    assert format_eur(Decimal("1234.5")) == "1.234,50"
    assert format_eur(Decimal("0")) == "0,00"

def test_building_on_tuesday_and_thursday():
    # Edificio por horas: martes y jueves de enero 2027 (4+4 limpiezas, 2h a 12 €)
    data = build_cuadrante(view_with(...), "Ana")
    martes, jueves = day(data, "MARTES"), day(data, "JUEVES")
    assert martes.rows == [PlanRow("Calle Sol 4", "", 2, "192,00")]
    assert jueves.rows == [PlanRow("Calle Sol 4", "", 2, "*")]
    assert data.has_repeated is True

def test_monthly_fee_building_shows_the_fee():
    # Martín Belda 32 por cuota 130 €, limpiado los lunes
    assert day(data, "LUNES").rows[0].amount == "130,00"

def test_fee_without_dated_cleanings_counts_in_totals_only():
    # cuota sin limpiezas con fecha: ninguna fila, pero cleanings_amount y total la incluyen

def test_amounts_come_from_totals():
    assert data.cleanings_amount == format_eur(t.hourly + t.fixed + t.fees)
    assert data.total == format_eur(t.total)

def test_notes_with_amount_are_other_jobs_and_notes_without_are_not():
    assert data.others == [OtherJob("", "Cristales portal", "25,00")]

def test_cleaning_notes_become_the_task():  # notas distintas del mismo edificio y día → "a; b"

def test_weekdays_always_present_weekend_only_if_used():
    assert [d.name for d in data.days] == ["LUNES", "MARTES", "MIÉRCOLES", "JUEVES", "VIERNES"]
    # con una limpieza en sábado → se añade "SÁBADO" al final

def test_employee_name_is_case_insensitive_and_unknown_raises():
    build_cuadrante(view, "ana")  # ok, employee == "Ana"
    with pytest.raises(InvalidCleaningData, match="No hay nada de Pepa"):
        build_cuadrante(view, "Pepa")

def test_month_name_and_year():
    assert (data.month_name, data.year) == ("ENERO", 2027)

def test_sample_is_full():
    s = sample_cuadrante()
    assert all(len(d.rows) == 6 for d in s.days[:5]) and len(s.others) == 3
```

Construye las `MonthView` a mano en el test (sin Postgres). Rellena los cuerpos con los valores de los comentarios.

- [ ] **Step 2: Ejecuta y comprueba que fallan**

Run: `uv run pytest tests/test_cuadrante_data.py -q`
Expected: FAIL (ImportError).

- [ ] **Step 3: Implementa**

- Valor de una limpieza: `amount` si no es None; si no, `hours * hourly_rate` si ambos; si no, 0 (las de cuota no suman: su importe es la cuota).
- Importe de un edificio: la cuota (`FeeView` de esa empleada y edificio) si existe; si no, suma de sus limpiezas.
- Orden de filas en un día: por primera fecha de aparición en el mes. La "primera fila" para el importe es la del primer día de la semana (lunes→domingo) donde aparece.
- `employee` vacío o desconocido en `view.totals` → `InvalidCleaningData(f"No hay nada de {employee} en {mes} {año}")`.

- [ ] **Step 4: Ejecuta**

Run: `uv run pytest tests/test_cuadrante_data.py -q`
Expected: PASS.

- [ ] **Step 5: Commit** — `Hito 16: datos del cuadrante (filas por día, V/SEM, importes una sola vez)`

---

### Task 2: Plantilla Jinja2 y PDF con Chromium

**Files:**
- Create: `templates/cuadrante.html.j2`, `templates/logo.png`, `app/infrastructure/pdf_render.py`
- Modify: `pyproject.toml`, `uv.lock` (`uv add playwright`; luego `uv run playwright install chromium`)
- Test: `tests/test_pdf_render.py`

**Interfaces:**
- Consumes: `CuadranteData`, `TemplateInvalid`, `sample_cuadrante()` (Task 1).
- Produces (`app/infrastructure/pdf_render.py`):
  - `DEFAULT_TEMPLATE_PATH`, `LOGO_PATH`; `default_template() -> str`.
  - `render_html(source: str, data: CuadranteData) -> str` — Jinja2 `Environment(autoescape=True, undefined=StrictUndefined)`; variables: los campos de `data` + `logo` (data URI PNG). Errores de sintaxis o de variable → `TemplateInvalid`.
  - `async html_to_pdf(html: str) -> bytes` — Playwright Chromium, un navegador por llamada; `page.route` aborta todo lo que no sea `data:`; `page.pdf(format="A4", print_background=True, prefer_css_page_size=True)`.
  - `count_pages(pdf: bytes) -> int` — cuenta `/Type /Page` (no `/Pages`) en los bytes.
  - `async validate_template(source: str) -> None` — compila, rellena `sample_cuadrante()`, exige que aparezcan en el HTML el nombre de la empleada, el total, el importe mensual y todos los edificios del ejemplo (si falta algo: `TemplateInvalid("Falta en el diseño: …")`), genera el PDF y exige 1 página (`TemplateInvalid(f"El diseño ocupa {n} páginas; tiene que caber en una")`).

Conversión de la plantilla original (`templates/Template_cudrantes.html` se queda tal cual como referencia):
- `<input>`/`<textarea>` → `<span>`/`<div>` con el valor; sin estilos de foco.
- Logo base64 → `templates/logo.png`; `src="{{ logo }}"`.
- Tabla `plan`: por cada `day` un bloque de altura fija 17.6mm con `rowspan` del nombre del día y una fila por `row` (línea fina `0.7pt solid var(--line)` entre filas); altura de fila = 17.6mm / max(len(rows), 1); fuente 7.5pt hasta 4 filas, 6.5pt de 5 a 6, 6pt a partir de 7.
- Otros trabajos: 3 filas mínimo (vacías si faltan); con más, misma altura total repartida.
- Horas extra y Observaciones: vacías. Firma: vacía.
- Nota al pie `* ya contado en otro día` solo si `has_repeated`.

- [ ] **Step 1: Tests que fallan**

```python
def test_render_fills_the_fields():
    html = render_html(default_template(), sample_cuadrante())
    assert "ENERO" in html and sample.employee in html and sample.total in html

def test_names_are_escaped():
    data = replace(sample, employee="Sol & <b>Luna</b>")
    assert "Sol &amp; &lt;b&gt;Luna" in render_html(default_template(), data)

def test_broken_template_is_invalid():
    with pytest.raises(TemplateInvalid): render_html("{% for %}", sample)
    with pytest.raises(TemplateInvalid): render_html("{{ nada }}", sample)

async def test_pdf_is_one_page_with_full_sample():
    pdf = await html_to_pdf(render_html(default_template(), sample_cuadrante()))
    assert pdf.startswith(b"%PDF") and count_pages(pdf) == 1

async def test_nine_buildings_in_a_day_still_one_page():
    # sample con 9 filas el lunes

async def test_external_urls_are_blocked():
    html = '<img src="https://example.com/x.png"><p>hola</p>'
    assert count_pages(await html_to_pdf(html)) == 1  # sin colgarse ni pedir red (route abortada)

async def test_validate_accepts_default_and_rejects_two_pages_or_missing_total():
    await validate_template(default_template())
    with pytest.raises(TemplateInvalid, match="2 páginas"): await validate_template(two_page_variant)
    with pytest.raises(TemplateInvalid, match="Falta"): await validate_template(template_without_total)
```

- [ ] **Step 2:** `uv run pytest tests/test_pdf_render.py -q` → FAIL (ImportError).
- [ ] **Step 3:** `uv add playwright`, `uv run playwright install chromium`, convierte la plantilla, implementa `pdf_render.py`.
- [ ] **Step 4:** `uv run pytest tests/test_pdf_render.py -q` → PASS. Guarda un PDF de ejemplo en el scratchpad y ábrelo (comprobación visual contra la plantilla original en el navegador).
- [ ] **Step 5: Commit** — `Hito 16: plantilla Jinja2 del cuadrante y PDF con Chromium (Playwright)`

---

### Task 3: Versiones de la plantilla en Postgres

**Files:**
- Create: `migrations/versions/0005_create_cuadrante_templates.py`, `app/infrastructure/template_store.py`
- Modify: `app/infrastructure/db.py` (`CuadranteTemplateRow`)
- Test: `tests/test_template_store.py` (fixture `pg_url` como `tests/test_cleaning_store.py`; TRUNCATE `cuadrante_templates`)

**Interfaces:**
- Consumes: `default_template()` (Task 2).
- Produces: tabla `cuadrante_templates(id serial pk, user_id varchar(32) not null, html text not null, note varchar(200) not null, created_at timestamptz default now())`, índice `(user_id, id)`; `PostgresTemplateStore(sessions)` con:
  - `async current(user_id: str) -> str` — la última versión; si no hay, `default_template()`.
  - `async save(user_id: str, html: str, note: str) -> int` — devuelve el número de versión (cuántas tiene esa usuaria).
  - `async undo(user_id: str) -> bool` — borra la última; `False` si no había ninguna.

- [ ] **Step 1: Tests que fallan**

```python
async def test_without_versions_uses_the_default(store):
    assert await store.current(ANA) == default_template()

async def test_save_and_current(store):
    assert await store.save(ANA, "<p>v1</p>", "negrita") == 1
    assert await store.save(ANA, "<p>v2</p>", "columna") == 2
    assert await store.current(ANA) == "<p>v2</p>"

async def test_undo_goes_back_and_then_to_default(store):
    ...; assert await store.undo(ANA) is True; assert await store.current(ANA) == "<p>v1</p>"
    await store.undo(ANA); assert await store.current(ANA) == default_template()
    assert await store.undo(ANA) is False

async def test_users_do_not_share_templates(store):
    await store.save(ANA, "<p>de Ana</p>", "x"); assert await store.current(LUIS) == default_template()
```

- [ ] **Step 2:** `uv run pytest tests/test_template_store.py -q` → FAIL.
- [ ] **Step 3:** Migración + fila + store. `uv run alembic upgrade head` en la base de desarrollo.
- [ ] **Step 4:** `uv run pytest tests/test_template_store.py tests/test_db.py -q` → PASS.
- [ ] **Step 5: Commit** — `Hito 16: versiones de la plantilla en Postgres (migración 0005)`

---

### Task 4: Herramientas del agente y cableado

**Files:**
- Create: `app/ai/cuadrante_tools.py`
- Modify: `app/ai/tools.py` (`execute_tool(..., cuadrante=None)`), `app/ai/agent.py` (`Agent(..., cuadrante=None)`), `app/ai/prompts.py` (`CUADRANTE_RULES`, `build_instructions(..., with_cuadrante=False)`), `app/main.py` (`make_cuadrante_access`, `app.state.cuadrante`, webhook `get_agent`), `scripts/ask_ai.py` (con `--drive` también activa el cuadrante)
- Test: `tests/test_cuadrante_tools.py`, añadidos en `tests/test_prompts.py`, `tests/test_agent.py`, `tests/test_main.py`

**Interfaces:**
- Consumes: `build_cuadrante`, `render_html`, `html_to_pdf`, `count_pages`, `validate_template`, `PostgresTemplateStore`, `PostgresCleaningStore.month_view`, `DriveAccess` (`store.create_folder/list_folder/move/upload`, `root_id`), `BIN_NAME` de `drive_tools`.
- Produces:
  - `@dataclass CuadranteAccess(cleanings: PostgresCleaningStore, templates: PostgresTemplateStore, drive: DriveAccess)`.
  - `CUADRANTE_TOOL_DEFINITIONS`, `CUADRANTE_REGISTRY` (mismo formato que `DRIVE_REGISTRY`):
    - `cuadrante_pdf{employee: str, month: "YYYY-MM"}` → `{"ok": True, "file": {"name": "Ana.pdf", "folder": "Enero 2027", "url": ...}, "replaced": bool}`.
    - `plantilla_ver{}` → `{"ok": True, "html": ...}`.
    - `plantilla_editar{edits: [{find: str, replace: str}] (1–20), note: str (≤200)}` → `{"ok": True, "version": n}`.
    - `plantilla_deshacer{}` → `{"ok": True, "undone": bool}`.
  - `make_cuadrante_access(settings, cleanings, drive) -> CuadranteAccess | None` — solo si hay cuadrantes y Drive.
- Reglas:
  - `cuadrante_pdf`: carpeta `"<Mes> <Año>"` (`"Enero 2027"`) con `create_folder` bajo la raíz; si en ella ya hay `"<Empleada>.pdf"`, se mueve a la Papelera de Kompai (`create_folder(BIN_NAME, root)` + `move`) y `replaced=True`; sube con `mime="application/pdf"`. Si el PDF sale de más de 1 página, se sube igual y se añade `"aviso": "El cuadrante ocupa N páginas"`.
  - `plantilla_editar`: aplica en orden; cada `find` debe aparecer exactamente una vez (`TemplateInvalid("No encuentro: …")` / `"… aparece N veces; añade más texto"`), luego `validate_template`, luego `save`. `TemplateInvalid` → `{"ok": False, "error": str(exc)}` sin guardar.
  - Fallo de Playwright → `{"ok": False, "error": "No he podido generar el PDF ahora mismo"}` (log solo el tipo de excepción).
  - `CUADRANTE_RULES` (en el prompt solo con `with_cuadrante`): usa `cuadrante_pdf` para cualquier PDF de cuadrante (uno por empleada; si piden "los cuadrantes de enero", uno por cada empleada del mes); no inventes importes; solo cambia el diseño si lo piden, primero `plantilla_ver`, cambios pequeños con `plantilla_editar`, y di qué cambiaste; "deshaz el diseño" → `plantilla_deshacer`.

- [ ] **Step 1: Tests que fallan** (Postgres con `pg_url`; Drive con `make_fake_drive` de `tests/fake_drive_server.py` + `McpDrive` en proceso; PDF real)

```python
async def test_pdf_is_uploaded_to_month_folder(access):
    r = await call(access, "cuadrante_pdf", {"employee": "Ana", "month": "2027-01"})
    assert r["ok"] and r["file"]["name"] == "Ana.pdf" and r["file"]["folder"] == "Enero 2027"
    assert fake_files_named("Ana.pdf")[0]["mimeType"] == "application/pdf"

async def test_second_pdf_replaces_the_first_into_the_bin(access):
    ...; assert r2["replaced"] is True
    assert [f for f in live_files() if f["title"] == "Ana.pdf"] == [one]  # el viejo, en Papelera

async def test_unknown_employee_uploads_nothing(access):
    r = await call(access, "cuadrante_pdf", {"employee": "Pepa", "month": "2027-01"})
    assert r["ok"] is False and "Pepa" in r["error"] and not uploads()

async def test_edit_saves_a_valid_change(access):
    r = await call(access, "plantilla_editar", {"edits": [{"find": "CUADRANTE MENSUAL", "replace": "CUADRANTE DEL MES"}], "note": "título"})
    assert r == {"ok": True, "version": 1}

async def test_edit_that_breaks_the_template_is_not_saved(access):
    r = await call(access, "plantilla_editar", {"edits": [{"find": "{{ total }}", "replace": ""}], "note": "x"})
    assert r["ok"] is False and await access.templates.current(ANA) == default_template()

async def test_edit_with_missing_or_repeated_text_fails(access): ...

async def test_view_has_no_logo_and_undo_restores(access):
    assert "base64" not in (await call(access, "plantilla_ver", {}))["html"]
    ...; assert (await call(access, "plantilla_deshacer", {}))["undone"] is True
```

Más: `test_prompts` (reglas solo con `with_cuadrante`, tareas siguen al final), `test_agent` (herramientas solo con `cuadrante`), `test_main` (`make_cuadrante_access` es `None` sin Drive).

- [ ] **Step 2:** `uv run pytest tests/test_cuadrante_tools.py tests/test_prompts.py tests/test_agent.py tests/test_main.py -q` → FAIL.
- [ ] **Step 3:** Implementa y cablea.
- [ ] **Step 4:** `uv run pytest -q` → todo PASS.
- [ ] **Step 5: Commit** — `Hito 16: herramientas cuadrante_pdf y plantilla (ver, editar, deshacer)`

---

### Task 5: Despliegue, prueba real y documentación

**Files:**
- Modify: `Dockerfile` (tras `uv sync`: `RUN uv run playwright install --with-deps chromium`), `docs/hitos/16-pdf-cuadrantes.md` (nuevo), `docs/conceptos/plantillas-y-pdf.md` (nuevo: Jinja2, autoescape, Chromium headless, por qué no WeasyPrint), `docs/ESTADO.md`

- [ ] **Step 1:** `docker compose -f deploy/compose.yml --env-file .env build` → construye (si Docker no está disponible en local, anotarlo y no bloquear).
- [ ] **Step 2: Prueba real** con `uv run python -m scripts.ask_ai --drive` sobre datos de prueba de un mes: "hazme el PDF del cuadrante de <empleada> de enero", "pon el título en rojo", "deshaz el cambio de diseño", y otra vez el PDF. Comprobar en Drive: carpeta, PDF de 1 página fiel a la plantilla, reemplazo a Papelera. Anotar tokens y tiempos.
- [ ] **Step 3:** Documentación (decisiones, mapeo de casillas, resultado real, coste, pendientes: horas extra).
- [ ] **Step 4:** `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Hito 16: Chromium en la imagen, prueba real y documentación`

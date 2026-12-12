# Hito 16: PDF de los cuadrantes con plantilla editable

**Objetivo:** que Kompai genere el cuadrante en PDF de cada empleada y mes **con el diseño de la empresa** (la plantilla de la usuaria, "Cabra Limpieza, S.L."), lo suba a Drive, y pueda **retocar ese diseño** cuando se le pida, con opción de deshacer.

Diseño: [../superpowers/specs/2026-12-12-pdf-cuadrantes-design.md](../superpowers/specs/2026-12-12-pdf-cuadrantes-design.md) · Plan: [../superpowers/plans/2026-12-12-hito-16-pdf-cuadrantes.md](../superpowers/plans/2026-12-12-hito-16-pdf-cuadrantes.md)

## Cómo funciona

```
"Hazme el PDF del cuadrante de Ana de enero"
  → agente pide cuadrante_pdf{employee: "Ana", month: "2027-01"}   (el modelo no da importes)
  → month_view (Postgres) → build_cuadrante: filas por día, V/SEM, importes (código, Decimal)
  → plantilla vigente (Postgres, o la original del repositorio) + datos → HTML (Jinja2)
  → Chromium sin ventana (Playwright) → PDF A4
  → Drive por MCP: Kompai/Enero 2027/Ana.pdf (el anterior, si lo había, a la Papelera de Kompai)
  → "Listo, aquí tienes el PDF: <enlace>"

"Pon el título en rojo"
  → plantilla_ver (HTML sin logo) → plantilla_editar{edits: [{find, replace}]}
  → comprobación: compila, rellena un ejemplo lleno, está todo, cabe en 1 página → nueva versión
"Deshaz el cambio de diseño" → plantilla_deshacer (borra la última versión)
```

## Decisiones

| Decisión | Por qué |
|---|---|
| **El diseño es de la usuaria; el agente solo lo ajusta** (usuaria) | PDF siempre iguales; antes se pensaba que el agente diseñara cada uno |
| **HTML como formato de la plantilla** (usuaria) | Es texto: el agente lo edita bien; se rellena con marcadores; un PDF o un Word no |
| **Chromium (Playwright)** en vez de WeasyPrint (usuaria, dependencia aprobada) | El PDF sale idéntico al navegador aunque el agente cambie el CSS (flex, grid); cuesta ~150 MB |
| **Plantilla en Postgres con versiones** | Deshacer = borrar la última; rápido; sin versiones, la original del repositorio |
| **Logo aparte** (`templates/logo.png`) | Eran 20 de los 25 KB: el modelo no lo ve al editar |
| **V/SEM = veces por semana**; **IMPORTE = total del mes del edificio**, solo en la primera fila; en las demás `*` (usuaria) | Sumar la columna no cobra dos veces |
| **La cuota mensual va en el IMPORTE de su edificio** (usuaria) | Observaciones queda vacía |
| **Filas de edificio grandes** (≥ 5,8 mm, el doble que al principio; 9 pt): mínimo 4 por día; con 5–6, más bajas (usuaria) | Los edificios son lo más importante del cuadrante |
| **Otros trabajos y horas extra: 1 fila baja** que crece con cada trabajo (usuaria) | Son excepcionales; el espacio libre va a la planificación |
| Edición por trozos (buscar y reemplazar) | Menos tokens y menos riesgo que reescribir el HTML entero |
| Horas extra vacías | No se guardan hoy; hito aparte |

## Prueba real (2026-12-12)

`uv run python -m scripts.ask_ai --cuadrantes --drive`, con el Drive de la desarrolladora:

| Mensaje | Herramientas | Resultado |
|---|---|---|
| Alta de "Ana Prueba", Calle Sol 4 a 12 €/h, martes y jueves de enero 2027, 2 h | add_employee, add_building, add_cleanings | ✅ |
| "Hazme el PDF del cuadrante de Ana Prueba de enero de 2027" | cuadrante_pdf | ✅ `Kompai/Enero 2027/Ana Prueba.pdf`: martes 192,00 · jueves `*` |
| "Pon el título CUADRANTE MENSUAL en rojo" | plantilla_ver, plantilla_editar | ✅ versión 1 |
| "Deshaz el cambio de diseño" | plantilla_deshacer | ✅ vuelve a la original |

También en Docker: la imagen genera el PDF (1 página) con el usuario sin privilegios.

**Coste:**
- Las reglas y herramientas del PDF añaden **~400 tokens** por mensaje (con cuadrantes y Drive, la primera vuelta ronda 2.950).
- **Editar el diseño** cuesta ~3.000 tokens más (el HTML de la plantilla), solo cuando se edita.
- Un PDF tarda **~3–6 s** (Chromium + 3–4 llamadas MCP).
- La imagen Docker pasa a **2,16 GB** (Chromium y sus librerías).

## Revisión independiente

No estaba lista para fusionar; cuatro arreglos (cada uno con su test, que fallaba antes):
- **Crítico — inyección en la plantilla:** el modelo edita la plantilla, y Jinja2 normal deja ejecutar Python del servidor (`{{ lipsum.__globals__['os'].popen(...) }}`): un texto malicioso leído de Drive podría haber hecho que el agente sacara las claves. Ahora: **`SandboxedEnvironment`**, render fuera del bucle de eventos y tope de 50.000 caracteres.
- **JavaScript en Chromium:** un `<script>` podía enviar datos por WebSocket (`page.route` no los ve). Ahora: Chromium **sin JavaScript**.
- **"Maria" no encontraba a "María":** el cuadrante compara nombres igual que el almacén (sin tildes).
- **Edificio con cuota y limpiezas extra:** la fila mostraba solo la cuota; ahora la suma.

## Problemas encontrados

- **`libatomic.so.1` no encontrada** al construir la imagen: el Node que trae Playwright la necesita y la imagen *slim* no la tiene → `apt-get install libatomic1`.
- Test con aritmética mal: 297 mm + 400 mm son 3 páginas, no 2.

## Pendientes

- Horas extra (cómo se guardan).
- Nombres muy largos se cortan con "…" en su fila.
- El PDF viejo va a la Papelera antes de subir el nuevo: si la subida falla, la carpeta queda sin PDF.
- La comprobación de "está el total" busca texto en el HTML (un comentario la engañaría).
- Un Chromium por PDF (memoria del VPS si coinciden varios).

## Archivos

- `templates/Template_cudrantes.html` (original de la usuaria, referencia) · `templates/cuadrante.html.j2` · `templates/logo.png`
- `app/domain/cuadrante.py` → `CuadranteData`, `PlanDay`, `PlanRow`, `OtherJob`, `TemplateInvalid`
- `app/application/cuadrante_data.py` → `build_cuadrante`, `format_eur`, `sample_cuadrante`
- `app/infrastructure/pdf_render.py` → `render_html`, `html_to_pdf`, `count_pages`, `validate_template`
- `app/infrastructure/template_store.py` + `migrations/versions/0005_create_cuadrante_templates.py`
- `app/ai/cuadrante_tools.py` → 4 herramientas · `app/ai/prompts.py` (`CUADRANTE_RULES`) · `app/ai/tools.py`, `app/ai/agent.py`, `app/main.py`, `app/api/whatsapp_webhook.py`, `scripts/ask_ai.py`
- `Dockerfile` → Chromium y `templates/`

**Al desplegar:** reconstruir la imagen y `alembic upgrade head` (migración 0005).

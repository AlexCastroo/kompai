# Hito 16: PDF de los cuadrantes con plantilla editable — Diseño

**Estado:** APROBADO por la usuaria (2026-12-12)

## Intención

Cada mes, la madre necesita un cuadrante en PDF **por empleada**: qué edificios limpia cada día, cuánto cobra y el total. La desarrolladora ha diseñado la plantilla (`templates/Template_cudrantes.html`, "Cabra Limpieza, S.L."). Kompai debe:
1. **Usar siempre esa plantilla** al crear o rehacer el PDF de una empleada y subirlo a Drive.
2. **Poder retocar la plantilla** cuando se le pida ("pon el total en negrita", "añade una columna"), y que a partir de entonces se use la versión retocada, con opción de deshacer.

Esto sustituye la decisión anterior ("el agente diseña cada PDF"): **el diseño es de la usuaria; el agente solo lo ajusta**. Así los PDF salen siempre iguales. Se mantiene la regla: **los datos e importes los pone el código, nunca el modelo**.

## Objetivos / no objetivos / anti-objetivos

- **Objetivos:** PDF A4 de una página por empleada y mes, fiel a la plantilla; subida a `Kompai/<Mes Año>/<Empleada>.pdf`; edición de la plantilla por el agente, con validación e historial.
- **No objetivos:** horas extra (no se guardan hoy; la sección sale vacía; hito aparte), imágenes o foto del folio (Hito 17), varias plantillas.
- **Anti-objetivos:** un importe escrito por el modelo; una plantilla rota guardada (que impida generar PDF); el logo en el contexto del modelo; un PDF que cambie de aspecto según el conversor.

## Enfoques

| Enfoque | Pros | Contras |
|---|---|---|
| **HTML + marcadores (Jinja2) → Chromium (Playwright) → PDF** ⭐ elegido | El PDF es idéntico al navegador (flex, grid, `@page`); el agente edita texto (HTML/CSS) | Chromium pesa ~150 MB en el servidor (aprobado por la usuaria) |
| HTML → WeasyPrint | Ligero, todo Python | Soporte parcial de flex/grid: puede no parecerse a la plantilla tras una edición; en Windows necesita GTK |
| Word/Docs o PDF de Canva | — | Difícil de editar por el agente; reconstruir |

Plantilla guardada en **Postgres con historial** (elegido) frente a Drive `Kompai/Plantillas/` (descartado por ahora: sin verificar que `read_file_content` devuelve el HTML tal cual, y +1–2 s por PDF).

## Cómo se rellena (decidido con la usuaria)

**Planificación semanal (LUNES…VIERNES):** cada día es un bloque con **hasta 6 filas, una por edificio, bien delimitadas** (línea fina entre filas):
- **EDIFICIO / CENTRO Y TAREA:** cada edificio que la empleada limpia ese día de la semana en el mes (el día sale de la fecha de cada limpieza; "todos los martes y jueves" ya se guarda como limpiezas con su fecha) + la nota de la limpieza como tarea, si la hay.
- **V/SEM.:** veces por semana que se limpia ese edificio en total (martes y jueves → 2 en ambas filas).
- **IMPORTE:** total del mes de ese edificio: la suma de sus limpiezas o, si el edificio va por **cuota mensual**, la cuota (decisión de la usuaria). **Solo en la primera fila donde aparece** el edificio; en las siguientes, `*` (nota al pie: "* ya contado en otro día").
- Más de 6 edificios en un día: las filas se hacen más bajas para que quepa en la página.

**Resto:**
- **Mes / Empleada / Año:** del mes pedido.
- **Importe mensual de limpiezas:** `EmployeeTotal.hourly + fixed + fees` (código, de la base de datos; nunca sumando la tabla).
- **Observaciones:** vacía (la escribe la madre a mano o se rellena en otro hito). Las cuotas **no** van aquí: van en el IMPORTE de su edificio.
- Cuota de un edificio sin ninguna limpieza con fecha en el mes: no tiene fila de día, pero cuenta en el importe mensual y el total (*decisión del constructor*).
- **Otros trabajos (3 filas):** notas de la empleada con importe (fecha vacía si no la hay). Si hay más de 3, filas más bajas.
- **Horas extra:** vacía de momento.
- **Total a cobrar:** `EmployeeTotal.total`.
- Importes en formato español: `1.234,50`.

## Plantilla y edición

- La plantilla original se convierte una vez: `<input>`/`<textarea>` → texto con marcadores Jinja2 (`{{ empleada }}`, bucles por día y edificio); el logo base64 sale a `templates/logo.png` y se inserta como `{{ logo }}` al generar.
- Se guarda en una tabla `cuadrante_templates` (id, html, created_at, nota) con historial; la vigente es la última. La primera versión se carga desde el repositorio.
- Herramientas del agente:
  - `cuadrante_pdf{employee, month}` → genera, sube a Drive y devuelve el enlace.
  - `plantilla_ver{}` → HTML vigente (sin logo, ~5 KB).
  - `plantilla_editar{edits: [{buscar, reemplazar}], nota}` → aplica los cambios por trozos; **antes de guardar** comprueba: cada `buscar` aparece exactamente una vez; Jinja2 compila; se rellena con datos de ejemplo (6 edificios por día, 3 otros trabajos); sale **una sola página** de PDF. Si falla, no guarda y devuelve el motivo.
  - `plantilla_deshacer{}` → vuelve a la versión anterior.
- Reglas en el prompt: usar `cuadrante_pdf` para cualquier PDF de cuadrante; editar la plantilla solo si se pide un cambio de diseño; decir qué cambió.

## Archivos (propuesta)

- `app/application/cuadrante_pdf.py` → construir los datos de la plantilla desde `month_view` + `monthly_totals` (puro, muy testeado).
- `app/infrastructure/pdf_render.py` → Jinja2 + Playwright (Chromium reutilizado; páginas contadas en el PDF).
- `app/infrastructure/template_store.py` → tabla y versiones.
- `app/ai/cuadrante_tools.py` → 4 herramientas.
- Subida: `McpDrive.upload` (Hito 15) en `Kompai/<Mes Año>/`; si ya existe el PDF de esa empleada y mes, el antiguo va a la Papelera de Kompai y se sube el nuevo.

## Riesgos

- Chromium en el VPS: instalar con `playwright install --with-deps chromium` (documentarlo en el despliegue).
- Coste: `plantilla_ver` ~1.500–2.000 tokens solo cuando se edita el diseño.
- Inyección: la plantilla no ejecuta JavaScript (Jinja2 con autoescape; Chromium sin red: `route` bloquea peticiones externas).

## Lo que queda al constructor

Nombres internos, estructura exacta de los marcadores, cómo se cuentan las páginas del PDF, tamaño de fuente mínimo al compactar filas.

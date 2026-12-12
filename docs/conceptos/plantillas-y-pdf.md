# Plantillas HTML y PDF

## Plantilla = diseño fijo + huecos

Una **plantilla** es un documento con huecos que el código rellena. Kompai usa **Jinja2** (el motor de plantillas más usado en Python):

```html
<span class="value">{{ employee }}</span>          ← un hueco
{% for day in days %} … {% endfor %}              ← repetir (una fila por día)
{% if has_repeated %}* ya contado{% endif %}      ← mostrar solo si…
```

Separar **diseño** (la plantilla) de **datos** (el código) permite que el diseño cambie sin tocar el cálculo, y que los importes los ponga siempre el código.

## Dos protecciones de Jinja2

- **`autoescape=True`:** si un nombre es `Sol & <b>Luna</b>`, sale como texto (`&amp; &lt;b&gt;`), no como HTML. Sin esto, un nombre podría romper el diseño o meter código.
- **`StrictUndefined`:** un hueco con un nombre que no existe (`{{ totla }}`) es un **error**, no un hueco en blanco silencioso. Así una edición equivocada se detecta antes de guardarla.

## Plantilla editable por el modelo = plantilla no fiable

Jinja2 normal deja llegar a Python desde la plantilla (`{{ lipsum.__globals__['os'] }}`): es la inyección de plantillas (**SSTI**). Si quien edita es un modelo, un texto malicioso que lea (de Drive, de un mensaje) podría hacerle escribir eso. Por eso Kompai usa **`SandboxedEnvironment`**: bloquea los atributos internos (`__globals__`, `__class__`…) y limita `range()`. Y Chromium se lanza **sin JavaScript**.

## HTML → PDF: por qué Chromium

Para pasar el HTML a PDF hace falta algo que entienda HTML y CSS:

| Opción | Cómo | Pros / contras |
|---|---|---|
| **Chromium headless** (Playwright) ⭐ | El navegador de verdad, sin ventana, "imprime" a PDF | Idéntico a lo que ves en el navegador (flex, grid, `@page`) · pesado (~150 MB y librerías) |
| WeasyPrint | Motor propio en Python | Ligero · CSS moderno incompleto: tras una edición podría no parecerse |
| xhtml2pdf / wkhtmltopdf | Motores antiguos | CSS muy limitado / abandonado |

*Headless* = sin ventana: el navegador corre en el servidor, sin pantalla.

Kompai lanza Chromium **sin red**: solo carga direcciones `data:` (el logo va incrustado así). Una plantilla no puede hacer que el servidor pida nada a internet.

## Validar antes de guardar

Cuando el agente edita el diseño, antes de guardarlo se comprueba con un **ejemplo lleno** (6 edificios por día):
1. Que compila (sin errores de Jinja2).
2. Que siguen apareciendo la empleada, el mes, los importes y todos los edificios.
3. Que el PDF ocupa **una sola página** (se cuentan los objetos `/Type /Page` del PDF).

Si algo falla, no se guarda y el agente explica el motivo. Cada versión se guarda aparte: deshacer es volver a la anterior.

En Kompai: [`app/infrastructure/pdf_render.py`](../../app/infrastructure/pdf_render.py) · [`templates/cuadrante.html.j2`](../../templates/cuadrante.html.j2) · [hitos/16-pdf-cuadrantes.md](../hitos/16-pdf-cuadrantes.md).

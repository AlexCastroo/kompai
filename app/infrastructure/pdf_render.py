"""Plantilla del cuadrante → HTML (Jinja2) → PDF (Chromium con Playwright). Hito 16.

- Jinja2 con autoescape: un nombre como "Sol & <b>Luna</b>" sale como texto, no como HTML.
- StrictUndefined: una variable que no existe es un error (no un hueco en blanco silencioso).
- Chromium sin red: solo se cargan URLs data: (el logo va incrustado así).
- La plantilla la edita el modelo, así que NO es de fiar (revisión del Hito 16):
  Jinja2 en sandbox (sin acceso a Python del servidor, range limitado) y Chromium
  sin JavaScript (un script podría sacar datos por WebSocket, que page.route no ve).
"""

import asyncio
import base64
import dataclasses
import logging
import re
from functools import cache
from pathlib import Path

from jinja2 import StrictUndefined, TemplateError
from jinja2.sandbox import SandboxedEnvironment
from playwright.async_api import Route, async_playwright

from app.application.cuadrante_data import sample_cuadrante
from app.domain.cuadrante import CuadranteData, TemplateInvalid

logger = logging.getLogger(__name__)

_TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
DEFAULT_TEMPLATE_PATH = _TEMPLATES / "cuadrante.html.j2"
LOGO_PATH = _TEMPLATES / "logo.png"

_env = SandboxedEnvironment(autoescape=True, undefined=StrictUndefined)
_PAGE = re.compile(rb"/Type\s*/Page(?![s\w])")


def default_template() -> str:
    """La plantilla original (la de la usuaria, convertida a Jinja2), sin el logo."""
    return DEFAULT_TEMPLATE_PATH.read_text(encoding="utf-8")


@cache
def _logo_data_uri() -> str:
    return "data:image/png;base64," + base64.b64encode(LOGO_PATH.read_bytes()).decode()


def render_html(source: str, data: CuadranteData) -> str:
    """Rellena la plantilla. Si no compila o usa algo que no existe → TemplateInvalid."""
    values = {f.name: getattr(data, f.name) for f in dataclasses.fields(data)}
    try:
        return _env.from_string(source).render(**values, logo=_logo_data_uri())
    except TemplateError as exc:  # incluye SecurityError del sandbox
        raise TemplateInvalid(f"La plantilla tiene un error: {exc.message}") from None
    except OverflowError:  # range() demasiado grande (el sandbox lo corta)
        raise TemplateInvalid("La plantilla tiene un bucle demasiado grande") from None


async def _only_data_urls(route: Route) -> None:
    if route.request.url.startswith("data:"):
        await route.continue_()
    else:
        await route.abort()


async def html_to_pdf(html: str) -> bytes:
    """Un Chromium por llamada (lo más simple; ~1 s): se usa pocas veces al mes."""
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            page = await browser.new_page(java_script_enabled=False)
            await page.route("**/*", _only_data_urls)
            await page.set_content(html, wait_until="load")
            return await page.pdf(format="A4", print_background=True, prefer_css_page_size=True)
        finally:
            await browser.close()


def count_pages(pdf: bytes) -> int:
    """Páginas del PDF: cada una es un objeto /Type /Page (el índice es /Type /Pages)."""
    return len(_PAGE.findall(pdf))


async def validate_template(source: str) -> None:
    """Comprueba una plantilla antes de guardarla: rellena un ejemplo lleno y cabe en 1 página."""
    sample = sample_cuadrante()
    html = await asyncio.to_thread(render_html, source, sample)
    required = {
        "el nombre de la empleada": sample.employee,
        "el mes": sample.month_name,
        "el total a cobrar": sample.total,
        "el importe mensual de limpiezas": sample.cleanings_amount,
        "las horas extra": sample.overtime[0].hours,
    }
    required |= {f"el edificio «{r.building}»": r.building for d in sample.days for r in d.rows}
    missing = [what for what, text in required.items() if text not in html]
    if missing:
        raise TemplateInvalid("Falta en el diseño: " + ", ".join(missing[:5]))
    pages = count_pages(await html_to_pdf(html))
    if pages != 1:
        raise TemplateInvalid(f"El diseño ocupa {pages} páginas; tiene que caber en una")

"""Añade la tabla de horas extra a las plantillas del cuadrante ya guardadas.

La plantilla del repositorio ya la trae; pero si una cuenta editó su diseño, su
versión guardada en la base es anterior y la tabla saldría vacía. Este script
sustituye SOLO los dos trozos que cambiaron y lo guarda como versión nueva (se
puede deshacer con plantilla_deshacer). Si esos trozos ya no están tal cual
(la cuenta los retocó), no toca nada y lo dice.

Uso (primero sin --yes: solo dice qué haría):
    uv run python -m scripts.upgrade_template
    uv run python -m scripts.upgrade_template --yes

En el VPS: kc run --rm app python -m scripts.upgrade_template [--yes]
"""

import argparse
import asyncio
import sys

from sqlalchemy import select

from app.config import get_settings
from app.domain.cuadrante import TemplateInvalid
from app.infrastructure.db import CuadranteTemplateRow, make_engine, make_session_factory
from app.infrastructure.pdf_render import default_template, validate_template
from app.infrastructure.template_store import PostgresTemplateStore

OLD_PIECES = (
    "{% set plan_height = 122 - (other_rows - 1) * small_row %}",
    """    <colgroup><col style="width:33.27%"><col style="width:33.27%"><col style="width:33.46%"></colgroup>
    <thead><tr><th>FECHA</th><th>HORAS REALIZADAS</th><th>IMPORTE</th></tr></thead>
    <tbody>
      <tr style="height:{{ '%.2f' % small_row }}mm"><td></td><td></td><td></td></tr>
    </tbody>""",
)
NEW_PIECES = (
    """{% set overtime_rows = [overtime | length, 1] | max %}
{% set plan_height = 122 - (other_rows - 1 + overtime_rows - 1) * small_row %}""",
    """    <colgroup><col style="width:14.48%"><col style="width:45.8%"><col style="width:18%"><col style="width:21.72%"></colgroup>
    <thead><tr><th>FECHA</th><th>MOTIVO / LIMPIEZA</th><th>HORAS</th><th>IMPORTE</th></tr></thead>
    <tbody>
      {% for i in range(overtime_rows) %}
      {% set row = overtime[i] if i < overtime | length else none %}
      <tr style="height:{{ '%.2f' % small_row }}mm">
        <td>{% if row %}{{ row.date }}{% endif %}</td>
        <td>{% if row %}{{ row.description }}{% endif %}</td>
        <td>{% if row %}{{ row.hours }}{% endif %}</td>
        <td>{% if row %}{{ row.amount }}{% endif %}</td>
      </tr>
      {% endfor %}
    </tbody>""",
)


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n")  # en Windows el repositorio tiene CRLF; en el VPS, LF


async def upgrade_template(templates: PostgresTemplateStore, user_id: str, apply: bool) -> str:
    """"sin versiones", "ya actualizada", "actualizada" o "no encontrado" (no toca nada)."""
    html = _lf(await templates.current(user_id))
    if html == _lf(default_template()):
        return "sin versiones"  # usa la del repositorio (o es idéntica): ya trae la tabla
    if "overtime" in html:
        return "ya actualizada"
    if not all(html.count(old) == 1 for old in OLD_PIECES):
        return "no encontrado"
    for old, new in zip(OLD_PIECES, NEW_PIECES):
        html = html.replace(old, new)
    try:
        await validate_template(html)  # cabe en una página y tiene todo (incluidas las horas extra)
    except TemplateInvalid as exc:
        return f"no válida, no se toca: {exc}"
    if apply:
        await templates.save(user_id, html, "Tabla de horas extra")
    return "actualizada"


async def main(apply: bool) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    engine = make_engine(get_settings().database_url.get_secret_value())
    sessions = make_session_factory(engine)
    try:
        async with sessions() as session:
            accounts = (await session.scalars(select(CuadranteTemplateRow.user_id).distinct())).all()
        templates = PostgresTemplateStore(sessions)
        for account in accounts:
            try:
                status = await upgrade_template(templates, account, apply)
            except Exception as exc:  # una cuenta no debe dejar a las demás sin procesar
                status = f"error, no se toca: {type(exc).__name__}"
            print(f"  {account}: {status}")
    finally:
        await engine.dispose()
    if not accounts:
        print("Ninguna cuenta tiene plantilla guardada: todas usan la del repositorio.")
    elif not apply:
        print("Sin cambios. Para aplicarlo, repite con --yes.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Añade la tabla de horas extra a las plantillas guardadas.")
    parser.add_argument("--yes", action="store_true", help="Guardar (sin esto, solo dice qué haría)")
    asyncio.run(main(parser.parse_args().yes))

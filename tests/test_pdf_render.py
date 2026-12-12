"""Hito 16: plantilla Jinja2 del cuadrante y PDF con Chromium (Playwright)."""

from dataclasses import replace

import pytest

from app.application.cuadrante_data import sample_cuadrante
from app.domain.cuadrante import PlanDay, PlanRow, TemplateInvalid
from app.infrastructure.pdf_render import (
    count_pages,
    default_template,
    html_to_pdf,
    render_html,
    validate_template,
)

SAMPLE = sample_cuadrante()


def test_render_fills_the_fields():
    html = render_html(default_template(), SAMPLE)

    assert "SEPTIEMBRE" in html and "2027" in html
    assert SAMPLE.employee in html and SAMPLE.total in html and SAMPLE.cleanings_amount in html
    assert SAMPLE.days[0].rows[0].building in html
    assert "ya contado en otro día" in html
    assert "data:image/png;base64," in html  # el logo se inyecta al renderizar


def test_footnote_only_when_something_is_repeated():
    html = render_html(default_template(), replace(SAMPLE, has_repeated=False))
    assert "ya contado en otro día" not in html


def test_template_has_no_logo_inside():
    # El modelo ve la plantilla: el logo (20 KB) no puede estar en ella.
    assert "base64" not in default_template()
    assert len(default_template()) < 12_000


def test_names_are_escaped():
    data = replace(SAMPLE, employee="Sol & <b>Luna</b>")
    assert "Sol &amp; &lt;b&gt;Luna&lt;/b&gt;" in render_html(default_template(), data)


def test_broken_template_is_invalid():
    with pytest.raises(TemplateInvalid):
        render_html("{% for %}", SAMPLE)
    with pytest.raises(TemplateInvalid):
        render_html("{{ nada }}", SAMPLE)


def test_count_pages():
    assert count_pages(b"%PDF /Type /Pages /Type /Page x /Type/Page y") == 2


@pytest.mark.anyio
async def test_pdf_is_one_page_with_full_sample():
    pdf = await html_to_pdf(render_html(default_template(), SAMPLE))
    assert pdf.startswith(b"%PDF")
    assert count_pages(pdf) == 1


@pytest.mark.anyio
async def test_many_buildings_in_a_day_and_weekend_still_one_page():
    nine = [PlanRow(f"Edificio largo número {i}", "escaleras", 1, "10,00") for i in range(9)]
    days = [PlanDay(SAMPLE.days[0].name, nine), *SAMPLE.days[1:], PlanDay("SÁBADO", nine[:2])]
    pdf = await html_to_pdf(render_html(default_template(), replace(SAMPLE, days=days)))
    assert count_pages(pdf) == 1


@pytest.mark.anyio
async def test_external_urls_are_blocked():
    html = '<img src="https://example.com/x.png"><p>hola</p>'
    assert count_pages(await html_to_pdf(html)) == 1


@pytest.mark.anyio
async def test_validate_accepts_the_default():
    await validate_template(default_template())


@pytest.mark.anyio
async def test_validate_rejects_two_pages():
    too_tall = default_template().replace("</body>", '<div style="height:100mm"></div></body>')
    with pytest.raises(TemplateInvalid, match="2 páginas"):
        await validate_template(too_tall)


@pytest.mark.anyio
async def test_validate_rejects_a_missing_total():
    without_total = default_template().replace("{{ total }}", "")
    with pytest.raises(TemplateInvalid, match="Falta"):
        await validate_template(without_total)

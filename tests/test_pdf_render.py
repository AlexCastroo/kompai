"""Hito 16: plantilla Jinja2 del cuadrante y PDF con Chromium (Playwright)."""

from dataclasses import replace

import pytest

from app.application.cuadrante_data import sample_cuadrante
from app.domain.cuadrante import OtherJob, OvertimeRow, PlanDay, PlanRow, TemplateInvalid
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


# --- Ajuste de la usuaria: edificios más grandes; otros trabajos y horas extra, 1 fila ---

import re  # noqa: E402

from app.domain.cuadrante import OtherJob  # noqa: E402


def _row_heights(html: str, table_class: str) -> list[float]:
    table = html.split(f'<table class="{table_class}">', 1)[1].split("</table>", 1)[0]
    return [float(h) for h in re.findall(r'<tr style="height:([\d.]+)mm', table)]


def test_building_rows_are_at_least_twice_the_old_height():
    # Antes: 17,6 mm / 6 filas = 2,93 mm por edificio. Ahora, al menos el doble.
    few = replace(SAMPLE, days=[PlanDay(d.name, d.rows[:2]) for d in SAMPLE.days], others=[])
    heights = _row_heights(render_html(default_template(), few), "plan")
    assert min(heights) >= 5.8


def test_other_jobs_and_extra_hours_have_one_short_row_when_empty():
    html = render_html(default_template(), replace(SAMPLE, others=[], overtime=[]))
    others, extra = _row_heights(html, "small others"), _row_heights(html, "small extra")
    assert len(others) == 1 and len(extra) == 1
    assert others[0] < 7.8 and extra[0] < 7.8


def test_other_jobs_grow_one_row_per_job():
    jobs = [OtherJob("", f"Trabajo {i}", "10,00") for i in range(4)]
    assert len(_row_heights(render_html(default_template(), replace(SAMPLE, others=jobs)), "small others")) == 4


@pytest.mark.anyio
async def test_full_month_with_many_other_jobs_is_still_one_page():
    jobs = [OtherJob("", f"Trabajo {i}", "10,00") for i in range(5)]
    pdf = await html_to_pdf(render_html(default_template(), replace(SAMPLE, others=jobs)))
    assert count_pages(pdf) == 1


# --- Revisión del Hito 16: la plantilla la edita el modelo → no es de fiar ---


def test_template_cannot_run_python():
    # Inyección en la plantilla (SSTI): sin sandbox ejecutaba comandos del servidor.
    evil = default_template() + "{{ lipsum.__globals__['os'].popen('echo PWNED').read() }}"
    with pytest.raises(TemplateInvalid):
        render_html(evil, SAMPLE)


def test_template_cannot_loop_forever():
    with pytest.raises(TemplateInvalid):
        render_html("{% for i in range(10**9) %}x{% endfor %}", SAMPLE)


@pytest.mark.anyio
async def test_javascript_does_not_run_in_the_pdf():
    # Con JavaScript, un <script> podía sacar datos por WebSocket (page.route no lo ve).
    # Si se ejecutara, este script añadiría altura y el PDF tendría 3 páginas.
    html = """<p>hola</p><script>document.body.innerHTML += '<div style="height:700mm"></div>'</script>"""
    assert count_pages(await html_to_pdf(html)) == 1


# --- Horas extra ---


def test_template_shows_overtime_with_reason():
    rows = [OvertimeRow("12/01", "Martín Belda 32", "2,5 h", "30,00"), OvertimeRow("14/01", "Portal", "1 h", "12,00")]

    html = render_html(default_template(), replace(SAMPLE, overtime=rows))

    assert len(_row_heights(html, "small extra")) == 2
    for text in ("12/01", "Martín Belda 32", "2,5 h", "30,00", "MOTIVO"):
        assert text in html


@pytest.mark.anyio
async def test_template_without_overtime_is_rejected():
    without = default_template().replace("{{ row.hours }}", "")

    with pytest.raises(TemplateInvalid, match="las horas extra"):
        await validate_template(without)


@pytest.mark.anyio
async def test_many_others_and_overtime_still_one_page():
    jobs = [OtherJob("", f"Trabajo {i}", "10,00") for i in range(3)]
    rows = [OvertimeRow("12/01", f"Motivo {i}", "2 h", "24,00") for i in range(3)]
    pdf = await html_to_pdf(render_html(default_template(), replace(SAMPLE, others=jobs, overtime=rows)))
    assert count_pages(pdf) == 1

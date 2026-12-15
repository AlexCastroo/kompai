"""Cuadrantes (Hito 13): alta de nombres y guardado de un mes en bloque."""

import logging
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.domain.cleanings import CleaningInput, ExtraWorkInput, FeeInput, InvalidCleaningData, NoteInput
from app.infrastructure.cleaning_store import PostgresCleaningStore
from app.infrastructure.db import make_engine, make_session_factory

pytestmark = pytest.mark.anyio

ANA = "34600000001"
LUIS = "34600000002"
JAN = date(2027, 1, 1)
TABLES = "employees, buildings, cleanings, monthly_fees, employee_notes"


@pytest.fixture
async def engine(pg_url):
    engine = make_engine(pg_url)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    yield engine
    await engine.dispose()


@pytest.fixture
async def store(engine):
    store = PostgresCleaningStore(make_session_factory(engine))
    # Datos base de la usuaria ANA.
    await store.add_employee(ANA, "Lucía")
    await store.add_employee(ANA, "Ana")
    await store.add_building(ANA, "Martín Belda 32", "monthly", "4 veces/mes", Decimal("130"))
    await store.add_building(ANA, "Calle Sol 4", "hourly", "3 veces/mes", Decimal("12"))
    return store


async def _count(engine, table: str) -> int:
    async with engine.connect() as conn:
        return await conn.scalar(text(f"SELECT count(*) FROM {table}"))


async def test_add_employee_and_building(engine):
    store = PostgresCleaningStore(make_session_factory(engine))

    employee = await store.add_employee(ANA, "  Lucía ")
    building = await store.add_building(ANA, "Martín Belda 32", "monthly", None, Decimal("130"))

    assert (employee.id, employee.name) == (1, "Lucía")  # sin espacios sobrantes
    assert building.id == 1
    assert building.default_price == Decimal("130.00")


async def test_add_employee_rejects_same_name_other_case(store):
    with pytest.raises(InvalidCleaningData, match="Ya existe la empleada «lucía»"):
        await store.add_employee(ANA, "lucía")


async def test_save_month_uses_building_defaults(store):
    result = await store.save_month(
        ANA,
        JAN,
        [
            CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Ana", hours=Decimal("3")),
            CleaningInput(date(2027, 1, 7), "Martín Belda 32", "Lucía"),
        ],
        fees=[FeeInput("Martín Belda 32", "Lucía", Decimal("130"))],
    )

    hourly, monthly = await store.cleanings(ANA, JAN)
    assert result.cleanings == 2
    assert (hourly.pay_mode, hourly.hours, hourly.hourly_rate) == (
        "hourly", Decimal("3.00"), Decimal("12.00"),
    )
    assert (monthly.pay_mode, monthly.amount) == ("monthly", None)


async def test_row_overrides_building_defaults(store):
    await store.save_month(
        ANA,
        JAN,
        [CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Ana", pay_mode="fixed", amount=Decimal("40"))],
    )

    [cleaning] = await store.cleanings(ANA, JAN)
    assert (cleaning.pay_mode, cleaning.amount, cleaning.hourly_rate) == (
        "fixed", Decimal("40.00"), None,
    )


async def test_names_ignore_case_and_spaces(store):
    result = await store.save_month(
        ANA,
        JAN,
        [CleaningInput(date(2027, 1, 7), "MARTÍN BELDA 32", "lucía ")],
        fees=[FeeInput(" martín belda 32", "LUCÍA", Decimal("130"))],
    )

    assert (result.cleanings, result.fees) == (1, 1)


async def test_unknown_names_are_listed(store, engine):
    rows = [
        CleaningInput(date(2027, 1, 7), "Calle Luna 3", "Marta"),
        CleaningInput(date(2027, 1, 8), "Calle Luna 3", "Marta"),  # repetidos: se nombran una vez
    ]

    with pytest.raises(InvalidCleaningData) as error:
        await store.save_month(ANA, JAN, rows)

    message = str(error.value)
    assert message.count("«Marta»") == 1
    assert message.count("«Calle Luna 3»") == 1
    assert await _count(engine, "cleanings") == 0


async def test_cannot_use_another_users_building(store):
    await store.add_building(LUIS, "Calle Mar 1", "fixed", None, Decimal("30"))

    with pytest.raises(InvalidCleaningData, match="No existen"):
        await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Calle Mar 1", "Ana")])


async def test_day_outside_month_is_rejected(store):
    with pytest.raises(InvalidCleaningData, match="^Fila 1:"):
        await store.save_month(ANA, JAN, [CleaningInput(date(2027, 2, 7), "Calle Sol 4", "Ana", hours=Decimal("3"))])


async def test_month_not_first_day_raises(store):
    with pytest.raises(InvalidCleaningData):
        await store.save_month(ANA, date(2027, 1, 15), [])


async def test_missing_default_price_is_a_row_error(store):
    await store.add_building(ANA, "Calle Luz 9", "fixed")  # sin precio por defecto

    with pytest.raises(InvalidCleaningData, match="^Fila 1:"):
        await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Calle Luz 9", "Ana")])


async def test_one_bad_row_saves_nothing(store, engine):
    good = CleaningInput(date(2027, 1, 8), "Calle Sol 4", "Ana", hours=Decimal("3"))
    rows = [
        CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Ana", hours=Decimal("3")),
        good,
        good,  # duplicada
    ]

    with pytest.raises(InvalidCleaningData, match="^Fila 3:"):
        await store.save_month(ANA, JAN, rows)

    assert await _count(engine, "cleanings") == 0


async def test_two_employees_same_cleaning(store):
    result = await store.save_month(
        ANA,
        JAN,
        [
            CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Lucía", hours=Decimal("2")),
            CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Ana", hours=Decimal("2")),
        ],
    )

    assert result.cleanings == 2


async def test_missing_fee_is_a_warning(store):
    row = CleaningInput(date(2027, 1, 7), "Martín Belda 32", "Lucía")

    without_fee = await store.save_month(ANA, JAN, [row])
    assert without_fee.warnings == ["Lucía tiene limpiezas mensuales en «Martín Belda 32» sin cuota."]

    # Al añadir la cuota (en otro guardado del mismo mes), el aviso desaparece.
    with_fee = await store.save_month(
        ANA, JAN, [], fees=[FeeInput("Martín Belda 32", "Lucía", Decimal("130"))]
    )
    assert with_fee.warnings == []


async def test_notes_are_saved(store):
    result = await store.save_month(
        ANA,
        JAN,
        [],
        notes=[
            NoteInput("Ana", "Cristales extra", Decimal("20")),
            NoteInput("Lucía", "Faltó el 14, sin descuento"),
        ],
    )

    assert result.notes == 2


async def test_errors_do_not_log_personal_data(store, caplog):
    caplog.set_level(logging.DEBUG)  # todos los niveles: si algo registra nombres, se ve
    row = CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Ana", hours=Decimal("3"))

    with pytest.raises(InvalidCleaningData):
        await store.save_month(ANA, JAN, [row, row])

    assert "Calle Sol" not in caplog.text
    assert ANA not in caplog.text


async def test_duplicate_check_uses_same_rule_as_save_month(store):
    # Postgres y Python pasan "İ" a minúsculas de forma distinta. El alta debe usar
    # la MISMA regla que save_month: si no, habría dos empleadas con la misma clave
    # y las limpiezas podrían ir a la equivocada.
    await store.add_employee(ANA, "İnés")  # "İnés"

    with pytest.raises(InvalidCleaningData, match="Ya existe"):
        await store.add_employee(ANA, "İnés".lower())  # "i̇nés" (i + punto)


async def test_connection_errors_are_not_reported_as_bad_rows(store, monkeypatch):
    # Si se cae Postgres, el modelo NO debe pedir a la madre que corrija una fila buena.
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.ext.asyncio import AsyncSession

    async def broken_flush(self, *args, **kwargs):
        raise OperationalError("INSERT ...", {}, Exception("conexión perdida"))

    monkeypatch.setattr(AsyncSession, "flush", broken_flush)

    with pytest.raises(OperationalError):
        await store.save_month(
            ANA, JAN, [CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Ana", hours=Decimal("3"))]
        )


async def test_names_ignore_accents(store):
    result = await store.save_month(
        ANA, JAN, [CleaningInput(date(2027, 1, 7), "Martin Belda 32", "lucia")]
    )

    assert result.cleanings == 1


async def test_add_employee_rejects_same_name_without_accent(store):
    await store.add_employee(ANA, "María")

    with pytest.raises(InvalidCleaningData, match="Ya existe"):
        await store.add_employee(ANA, "Maria")


async def test_add_employee_rejects_empty_name(store):
    with pytest.raises(InvalidCleaningData, match="El nombre no puede estar vacío."):
        await store.add_employee(ANA, "   ")
    with pytest.raises(InvalidCleaningData, match="El nombre no puede estar vacío."):
        await store.add_building(ANA, "   ", "fixed")


async def test_negative_default_price_is_rejected(store):
    with pytest.raises(InvalidCleaningData, match="precio"):
        await store.add_building(ANA, "Calle Luna 3", "fixed", None, Decimal("-1"))


async def test_invalid_building_pay_mode_has_clear_message(store):
    with pytest.raises(InvalidCleaningData, match="forma de pago"):
        await store.add_building(ANA, "Calle Luna 3", "weekly")


async def test_unknown_names_listed_once_ignoring_case(store):
    rows = [
        CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Marta", hours=Decimal("1")),
        CleaningInput(date(2027, 1, 8), "Calle Sol 4", "marta", hours=Decimal("1")),
    ]

    with pytest.raises(InvalidCleaningData) as error:
        await store.save_month(ANA, JAN, rows)

    assert str(error.value).count("arta»") == 1


# --- Hito 14: cuota que se sustituye, borrar y vista del mes ---


async def test_set_monthly_fee_creates_then_replaces(store, engine):
    fee, previous = await store.set_monthly_fee(ANA, JAN, "Martín Belda 32", "Lucía", Decimal("130"))
    assert (fee.amount, previous) == (Decimal("130.00"), None)

    fee, previous = await store.set_monthly_fee(ANA, JAN, "martin belda 32", "lucia", Decimal("140"))
    assert (fee.amount, previous) == (Decimal("140.00"), Decimal("130.00"))
    assert await _count(engine, "monthly_fees") == 1


async def test_set_monthly_fee_unknown_names(store):
    with pytest.raises(InvalidCleaningData, match="No existen"):
        await store.set_monthly_fee(ANA, JAN, "Martín Belda 32", "Marta", Decimal("130"))


async def test_delete_entry_removes_cleaning(store):
    await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Martín Belda 32", "Lucía")])

    # Dice QUÉ ha borrado: sin confirmación previa, es la única forma de que la
    # usuaria note si el modelo borró otra cosa (revisión del Hito 14).
    assert await store.delete_entry(ANA, "cleaning", 1) == "limpieza del 2027-01-07 de Lucía en Martín Belda 32"
    assert await store.cleanings(ANA, JAN) == []


async def test_delete_entry_of_another_user_is_not_found(store):
    await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Martín Belda 32", "Lucía")])

    assert await store.delete_entry(LUIS, "cleaning", 1) is None
    assert len(await store.cleanings(ANA, JAN)) == 1


async def test_delete_entry_fee_and_note(store):
    await store.set_monthly_fee(ANA, JAN, "Martín Belda 32", "Lucía", Decimal("130"))
    await store.save_month(ANA, JAN, [], notes=[NoteInput("Ana", "Cristales", Decimal("20"))])

    assert await store.delete_entry(ANA, "fee", 1) == "cuota de 130.00 € de Lucía en Martín Belda 32 (2027-01)"
    assert await store.delete_entry(ANA, "note", 1) == "nota «Cristales» de Ana (2027-01)"
    view = await store.month_view(ANA, JAN)
    assert (view.fees, view.notes) == ([], [])


async def test_month_view_has_names_ids_and_totals(store):
    await store.save_month(
        ANA,
        JAN,
        [
            *[CleaningInput(date(2027, 1, d), "Martín Belda 32", "Lucía") for d in (14, 21, 28, 7)],
            CleaningInput(date(2027, 1, 8), "Calle Sol 4", "Ana", hours=Decimal("3")),
            CleaningInput(date(2027, 1, 15), "Calle Sol 4", "Ana", hours=Decimal("3")),
            CleaningInput(date(2027, 1, 22), "Calle Sol 4", "Ana", hours=Decimal("2.5")),
        ],
        fees=[FeeInput("Martín Belda 32", "Lucía", Decimal("130"))],
        notes=[NoteInput("Ana", "Cristales extra", Decimal("20"))],
    )

    view = await store.month_view(ANA, JAN)

    assert view.month == JAN
    assert [(c.day.day, c.building, c.employee) for c in view.cleanings[:2]] == [
        (7, "Martín Belda 32", "Lucía"),
        (8, "Calle Sol 4", "Ana"),
    ]
    assert view.cleanings[0].id == 4  # el id de la fila, para poder borrarla
    assert (view.fees[0].employee, view.fees[0].building, view.fees[0].amount) == (
        "Lucía", "Martín Belda 32", Decimal("130.00"),
    )
    assert (view.notes[0].employee, view.notes[0].text) == ("Ana", "Cristales extra")
    assert [t.total for t in view.totals] == [Decimal("122.00"), Decimal("130.00")]


# --- Horas extra y otros trabajos ---


def _overtime(employee="Lucía", day=date(2027, 1, 12)):
    return ExtraWorkInput(employee, day, "overtime", "Martín Belda 32", Decimal("2.5"), Decimal("30"))


def _other(employee="Lucía", day=date(2027, 1, 20)):
    return ExtraWorkInput(employee, day, "other", "Cristales del portal", None, Decimal("45"))


async def test_extra_work_is_saved_and_counted(store):
    saved = await store.add_extra_work(ANA, JAN, [_other(), _overtime()])

    view = await store.month_view(ANA, JAN)
    assert saved == 2
    assert [(e.kind, e.day.day) for e in view.extras] == [("overtime", 12), ("other", 20)]  # por fecha
    assert view.extras[0].hours == Decimal("2.50") and view.extras[0].description == "Martín Belda 32"
    lucia = next(t for t in view.totals if t.name == "Lucía")
    assert lucia.extras == Decimal("75.00") and lucia.total == Decimal("75.00")


async def test_extra_work_unknown_employee_saves_nothing(store):
    with pytest.raises(InvalidCleaningData, match="Nadia"):
        await store.add_extra_work(ANA, JAN, [_overtime(), _other(employee="Nadia")])

    assert (await store.month_view(ANA, JAN)).extras == []


async def test_extra_work_day_outside_month_is_rejected(store):
    with pytest.raises(InvalidCleaningData, match="no es del mes"):
        await store.add_extra_work(ANA, JAN, [_overtime(day=date(2027, 2, 3))])


async def test_delete_extra_says_what_and_respects_account(store):
    await store.add_extra_work(ANA, JAN, [_overtime()])
    extra_id = (await store.month_view(ANA, JAN)).extras[0].id

    assert await store.delete_entry(LUIS, "extra", extra_id) is None  # de otra cuenta: no existe
    deleted = await store.delete_entry(ANA, "extra", extra_id)

    assert deleted == "hora extra de Lucía el 12/01/2027: Martín Belda 32 (2.5 h, 30.00 €)"
    assert (await store.month_view(ANA, JAN)).extras == []


async def test_delete_extra_with_whole_tens_of_hours_reads_well(store):
    await store.add_extra_work(ANA, JAN, [ExtraWorkInput("Lucía", date(2027, 1, 12), "overtime", "Portal", Decimal("10"), Decimal("120"))])
    extra_id = (await store.month_view(ANA, JAN)).extras[0].id

    deleted = await store.delete_entry(ANA, "extra", extra_id)

    assert "(10 h, 120.00 €)" in deleted


# --- Nombres de la cuenta y parecidos (transcripción con nombres) ---


async def test_names_lists_employees_then_buildings_of_the_account(store):
    await store.add_employee(LUIS, "Pedro")

    assert await store.names(ANA) == ["Ana", "Lucía", "Calle Sol 4", "Martín Belda 32"]


async def test_unknown_name_suggests_similar_one(store):
    await store.add_employee(ANA, "Sierri")

    with pytest.raises(InvalidCleaningData) as error:
        await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Calle Sol 4", "cierre")])

    message = str(error.value)
    assert message.startswith("No existen: ")
    assert "«cierre» (¿quizá Sierri?)" in message


async def test_unknown_name_without_similar_has_no_suggestion(store):
    with pytest.raises(InvalidCleaningData) as error:
        await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Calle Sol 4", "Xavier")])

    assert "quizá" not in str(error.value)


async def test_suggestions_never_show_other_accounts_names(store):
    await store.add_employee(LUIS, "Sierri")

    with pytest.raises(InvalidCleaningData) as error:
        await store.save_month(ANA, JAN, [CleaningInput(date(2027, 1, 7), "Calle Sol 4", "cierre")])

    assert "Sierri" not in str(error.value)


async def test_extra_work_unknown_employee_suggests_similar_one(store):
    await store.add_employee(ANA, "Sierri")

    with pytest.raises(InvalidCleaningData, match=r"«cierre» \(¿quizá Sierri\?\)"):
        await store.add_extra_work(ANA, JAN, [_overtime(employee="cierre")])

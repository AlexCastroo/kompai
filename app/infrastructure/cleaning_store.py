"""Almacén de los cuadrantes de limpieza (Hito 13), en PostgreSQL.

Pensado para que al modelo le resulte fácil:
- trabaja con NOMBRES ("Lucía", "Martín Belda 32"), no con ids;
- lo que una limpieza no diga (forma de pago, precio) sale del edificio;
- un mes entero se guarda con UNA llamada y en UNA transacción: si una fila
  falla, no se guarda ninguna y el error dice qué fila es.

Los errores son InvalidCleaningData con un mensaje en español para el modelo.
Nunca se registran en el log (llevan nombres e importes).

Ver docs/superpowers/specs/2026-12-10-base-de-datos-cuadrantes-design.md
"""

import difflib
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, case, exists, func, select
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.cleanings import (
    Building,
    Cleaning,
    CleaningInput,
    CleaningView,
    Employee,
    EmployeeTotal,
    EntryKind,
    ExtraWorkInput,
    ExtraWorkView,
    FeeInput,
    FeeView,
    InvalidCleaningData,
    MonthlyFee,
    MonthView,
    NoteInput,
    NoteView,
    PayMode,
    SaveResult,
    name_key,
)
from app.infrastructure.db import (
    BuildingRow,
    CleaningRow,
    EmployeeNoteRow,
    EmployeeRow,
    ExtraWorkRow,
    MonthlyFeeRow,
)

# Restricción de Postgres que ha fallado → explicación para el modelo.
_CONSTRAINT_MESSAGES = {
    "uq_cleanings_day_building_employee": "ya hay una limpieza de esa empleada en ese edificio ese día",
    "ck_cleanings_pay_fields": (
        "los datos no encajan con la forma de pago (por horas: horas y precio por hora; "
        "precio cerrado: importe; mensual: sin importes, el dinero va en la cuota)"
    ),
    "ck_cleanings_pay_mode": "forma de pago desconocida (hourly, fixed o monthly)",
    "ck_cleanings_positive": "las horas deben ser mayores que 0 y los importes no pueden ser negativos",
    "uq_monthly_fees_month_building_employee": "ya hay una cuota de esa empleada en ese edificio este mes",
    "ck_monthly_fees_amount": "la cuota no puede ser negativa",
    "ck_extra_work_hours": "las horas van solo en las horas extra (y deben ser mayores que 0)",
    "ck_extra_work_amount": "el importe no puede ser negativo",
    "ck_extra_work_kind": "tipo desconocido (other u overtime)",
    "ck_buildings_default_pay_mode": "forma de pago desconocida (hourly, fixed o monthly)",
    "ck_buildings_default_price": "el precio por defecto no puede ser negativo",
    # Dos altas a la vez con el mismo nombre: la comprobación previa no basta.
    "uq_employees_user_name": "ya existe con ese nombre",
    "uq_buildings_user_name": "ya existe con ese nombre",
}


class PostgresCleaningStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def names(self, user_id: str) -> list[str]:
        """Empleadas y edificios de la cuenta (las empleadas primero), tal como se guardaron.

        Los usa la transcripción de las notas de voz como vocabulario esperado.
        """
        async with self._sessions() as session:
            employees = await session.scalars(
                select(EmployeeRow.name).where(EmployeeRow.user_id == user_id).order_by(EmployeeRow.name)
            )
            buildings = await session.scalars(
                select(BuildingRow.name).where(BuildingRow.user_id == user_id).order_by(BuildingRow.name)
            )
            return [*employees, *buildings]

    async def add_employee(self, user_id: str, name: str) -> Employee:
        name = _clean_name(name)
        async with self._sessions() as session, session.begin():
            if _key(name) in await _by_name(session, EmployeeRow, user_id):
                raise InvalidCleaningData(f"Ya existe la empleada «{name}».")
            row = EmployeeRow(user_id=user_id, name=name)
            session.add(row)
            await _flush(session, "Empleada")  # también asigna el id
            return Employee(id=row.id, name=row.name)

    async def add_building(
        self,
        user_id: str,
        name: str,
        default_pay_mode: PayMode,
        schedule: str | None = None,
        default_price: Decimal | None = None,
    ) -> Building:
        name = _clean_name(name)
        async with self._sessions() as session, session.begin():
            if _key(name) in await _by_name(session, BuildingRow, user_id):
                raise InvalidCleaningData(f"Ya existe el edificio «{name}».")
            row = BuildingRow(
                user_id=user_id,
                name=name,
                schedule=schedule,
                default_pay_mode=default_pay_mode,
                default_price=default_price,
            )
            session.add(row)
            await _flush(session, "Edificio")
            await session.refresh(row)  # default_price tal como lo guarda Postgres (2 decimales)
            return _to_building(row)

    async def save_month(
        self,
        user_id: str,
        month: date,
        cleanings: list[CleaningInput],
        fees: list[FeeInput] | None = None,
        notes: list[NoteInput] | None = None,
    ) -> SaveResult:
        """Guarda limpiezas, cuotas y notas de un mes: todo o nada."""
        fees = fees or []
        notes = notes or []
        _check_first_day(month)

        # session.begin(): si algo lanza una excepción, se deshace TODO lo del bloque.
        async with self._sessions() as session, session.begin():
            employees = await _by_name(session, EmployeeRow, user_id)
            buildings = await _by_name(session, BuildingRow, user_id)
            _check_names_exist(cleanings, fees, notes, employees, buildings)

            for number, item in enumerate(cleanings, start=1):
                building = buildings[_key(item.building)]
                session.add(
                    _cleaning_row(user_id, month, item, building, employees[_key(item.employee)], number)
                )
                await _flush(session, f"Fila {number}")

            for number, fee in enumerate(fees, start=1):
                session.add(
                    MonthlyFeeRow(
                        user_id=user_id,
                        month=month,
                        building_id=buildings[_key(fee.building)].id,
                        employee_id=employees[_key(fee.employee)].id,
                        amount=fee.amount,
                    )
                )
                await _flush(session, f"Cuota {number}")

            for number, note in enumerate(notes, start=1):
                session.add(
                    EmployeeNoteRow(
                        user_id=user_id,
                        employee_id=employees[_key(note.employee)].id,
                        month=month,
                        text=note.text,
                        amount=note.amount,
                    )
                )
                await _flush(session, f"Nota {number}")

            warnings = await _missing_fee_warnings(session, user_id, month)

        return SaveResult(len(cleanings), len(fees), len(notes), warnings)

    async def add_extra_work(self, user_id: str, month: date, items: list[ExtraWorkInput]) -> int:
        """Horas extra y otros trabajos de un mes: todos o ninguno."""
        _check_first_day(month)
        async with self._sessions() as session, session.begin():
            employees = await _by_name(session, EmployeeRow, user_id)
            missing = list(dict.fromkeys(i.employee.strip() for i in items if _key(i.employee) not in employees))
            if missing:
                found = ", ".join(f"empleada «{m}»{_suggest(m, employees)}" for m in missing)
                raise InvalidCleaningData(
                    f"No existen: {found}. Pregunta si hay que darlas de alta o si se refería a otro nombre."
                )
            for number, item in enumerate(items, start=1):
                if item.day.replace(day=1) != month:
                    raise InvalidCleaningData(
                        f"Trabajo {number}: la fecha {item.day:%d/%m/%Y} no es del mes {month:%m/%Y}."
                    )
                session.add(
                    ExtraWorkRow(
                        user_id=user_id,
                        employee_id=employees[_key(item.employee)].id,
                        day=item.day,
                        kind=item.kind,
                        description=item.description.strip(),
                        hours=item.hours,
                        amount=item.amount,
                    )
                )
                await _flush(session, f"Trabajo {number}")
        return len(items)

    async def monthly_totals(self, user_id: str, month: date) -> list[EmployeeTotal]:
        """Lo que cobra cada empleada en un mes (todas, también las que tienen 0).

        Una consulta: tres subconsultas (limpiezas, cuotas, notas) sumadas por
        empleada y unidas a employees con LEFT JOIN, para que una empleada sin
        datos ese mes salga igualmente (COALESCE convierte su NULL en 0).
        """
        _check_first_day(month)
        cleaning_sums = (
            select(
                CleaningRow.employee_id,
                # Cada limpieza por horas se redondea a céntimos ANTES de sumar.
                func.sum(
                    case(
                        (CleaningRow.pay_mode == "hourly",
                         func.round(CleaningRow.hours * CleaningRow.hourly_rate, 2)),
                        else_=0,
                    )
                ).label("hourly"),
                func.sum(
                    case((CleaningRow.pay_mode == "fixed", CleaningRow.amount), else_=0)
                ).label("fixed"),
            )
            .where(
                CleaningRow.user_id == user_id,
                CleaningRow.day >= month,
                CleaningRow.day < _next_month(month),
            )
            .group_by(CleaningRow.employee_id)
            .subquery()
        )
        fee_sums = _sum_by_employee(MonthlyFeeRow, user_id, month)
        note_sums = _sum_by_employee(EmployeeNoteRow, user_id, month)  # NULL no suma
        extra_sums = (
            select(ExtraWorkRow.employee_id, func.sum(ExtraWorkRow.amount).label("amount"))
            .where(
                ExtraWorkRow.user_id == user_id,
                ExtraWorkRow.day >= month,
                ExtraWorkRow.day < _next_month(month),
            )
            .group_by(ExtraWorkRow.employee_id)
            .subquery()
        )

        query = (
            select(
                EmployeeRow.id,
                EmployeeRow.name,
                func.coalesce(cleaning_sums.c.hourly, 0),
                func.coalesce(cleaning_sums.c.fixed, 0),
                func.coalesce(fee_sums.c.amount, 0),
                func.coalesce(note_sums.c.amount, 0),
                func.coalesce(extra_sums.c.amount, 0),
            )
            .outerjoin(cleaning_sums, cleaning_sums.c.employee_id == EmployeeRow.id)
            .outerjoin(fee_sums, fee_sums.c.employee_id == EmployeeRow.id)
            .outerjoin(note_sums, note_sums.c.employee_id == EmployeeRow.id)
            .outerjoin(extra_sums, extra_sums.c.employee_id == EmployeeRow.id)
            .where(EmployeeRow.user_id == user_id)
            .order_by(EmployeeRow.name)
        )
        async with self._sessions() as session:
            rows = await session.execute(query)
            return [
                EmployeeTotal(
                    employee_id=employee_id,
                    name=name,
                    hourly=Decimal(hourly),
                    fixed=Decimal(fixed),
                    fees=Decimal(fees),
                    adjustments=Decimal(adjustments),
                    extras=Decimal(extras),
                    total=Decimal(hourly) + Decimal(fixed) + Decimal(fees) + Decimal(adjustments) + Decimal(extras),
                )
                for employee_id, name, hourly, fixed, fees, adjustments, extras in rows
            ]

    async def set_monthly_fee(
        self, user_id: str, month: date, building: str, employee: str, amount: Decimal
    ) -> tuple[MonthlyFee, Decimal | None]:
        """Pone la cuota de una empleada en un edificio ese mes (Hito 14).

        Si ya había una, la SUSTITUYE y devuelve el importe anterior (para que
        Kompai pueda decir "antes 130, ahora 140"); si no, devuelve None.
        """
        _check_first_day(month)
        async with self._sessions() as session, session.begin():
            employees = await _by_name(session, EmployeeRow, user_id)
            buildings = await _by_name(session, BuildingRow, user_id)
            _check_names_exist([], [FeeInput(building, employee, amount)], [], employees, buildings)
            building_id = buildings[_key(building)].id
            employee_id = employees[_key(employee)].id
            row = await session.scalar(
                select(MonthlyFeeRow).where(
                    MonthlyFeeRow.month == month,
                    MonthlyFeeRow.building_id == building_id,
                    MonthlyFeeRow.employee_id == employee_id,
                )
            )
            previous = None if row is None else row.amount
            if row is None:
                row = MonthlyFeeRow(
                    user_id=user_id,
                    month=month,
                    building_id=building_id,
                    employee_id=employee_id,
                    amount=amount,
                )
                session.add(row)
            else:
                row.amount = amount
            await _flush(session, "Cuota")
            await session.refresh(row)  # el importe tal como lo guarda Postgres (2 decimales)
            return (
                MonthlyFee(row.id, row.month, row.building_id, row.employee_id, row.amount),
                previous,
            )

    async def delete_entry(self, user_id: str, kind: EntryKind, entry_id: int) -> str | None:
        """Borra una limpieza, cuota, nota o trabajo extra y devuelve QUÉ ha borrado, en una frase.

        Sin confirmación previa, decirlo es la única forma de que la usuaria note
        si se borró otra cosa. None si no existe o es de otra usuaria.
        """
        table = {
            "cleaning": CleaningRow, "fee": MonthlyFeeRow, "note": EmployeeNoteRow, "extra": ExtraWorkRow
        }[kind]
        async with self._sessions() as session, session.begin():
            # Filtramos por id Y user_id: nunca se borra nada de otra usuaria.
            row = await session.scalar(
                select(table).where(table.id == entry_id, table.user_id == user_id)
            )
            if row is None:
                return None
            description = await _describe(session, kind, row)
            await session.delete(row)
            return description

    async def month_view(self, user_id: str, month: date) -> MonthView:
        """Todo lo de un mes, con nombres e ids (para consultar y para borrar)."""
        _check_first_day(month)
        cleanings_query = (
            select(CleaningRow, BuildingRow.name, EmployeeRow.name)
            .join(BuildingRow, BuildingRow.id == CleaningRow.building_id)
            .join(EmployeeRow, EmployeeRow.id == CleaningRow.employee_id)
            .where(
                CleaningRow.user_id == user_id,
                CleaningRow.day >= month,
                CleaningRow.day < _next_month(month),
            )
            .order_by(CleaningRow.day, CleaningRow.id)
        )
        fees_query = (
            select(MonthlyFeeRow, BuildingRow.name, EmployeeRow.name)
            .join(BuildingRow, BuildingRow.id == MonthlyFeeRow.building_id)
            .join(EmployeeRow, EmployeeRow.id == MonthlyFeeRow.employee_id)
            .where(MonthlyFeeRow.user_id == user_id, MonthlyFeeRow.month == month)
            .order_by(MonthlyFeeRow.id)
        )
        notes_query = (
            select(EmployeeNoteRow, EmployeeRow.name)
            .join(EmployeeRow, EmployeeRow.id == EmployeeNoteRow.employee_id)
            .where(EmployeeNoteRow.user_id == user_id, EmployeeNoteRow.month == month)
            .order_by(EmployeeNoteRow.id)
        )
        extras_query = (
            select(ExtraWorkRow, EmployeeRow.name)
            .join(EmployeeRow, EmployeeRow.id == ExtraWorkRow.employee_id)
            .where(
                ExtraWorkRow.user_id == user_id,
                ExtraWorkRow.day >= month,
                ExtraWorkRow.day < _next_month(month),
            )
            .order_by(ExtraWorkRow.day, ExtraWorkRow.id)
        )
        async with self._sessions() as session:
            cleanings = [
                CleaningView(
                    c.id, c.day, building, employee, c.pay_mode,
                    c.hours, c.hourly_rate, c.amount, c.note,
                )
                for c, building, employee in await session.execute(cleanings_query)
            ]
            fees = [
                FeeView(f.id, building, employee, f.amount)
                for f, building, employee in await session.execute(fees_query)
            ]
            notes = [
                NoteView(n.id, employee, n.text, n.amount)
                for n, employee in await session.execute(notes_query)
            ]
            extras = [
                ExtraWorkView(e.id, employee, e.day, e.kind, e.description, e.hours, e.amount)
                for e, employee in await session.execute(extras_query)
            ]
        totals = await self.monthly_totals(user_id, month)
        return MonthView(month, cleanings, fees, notes, totals, extras)

    async def cleanings(self, user_id: str, month: date) -> list[Cleaning]:
        """Las limpiezas de un mes, por fecha (y por orden de alta el mismo día)."""
        _check_first_day(month)
        query = (
            select(CleaningRow)
            .where(
                CleaningRow.user_id == user_id,
                CleaningRow.day >= month,
                CleaningRow.day < _next_month(month),
            )
            .order_by(CleaningRow.day, CleaningRow.id)
        )
        async with self._sessions() as session:
            return [_to_cleaning(row) for row in await session.scalars(query)]


async def _describe(session: AsyncSession, kind: EntryKind, row) -> str:
    """Frase corta de una fila, con nombres (para decir qué se ha borrado)."""
    employee = await session.get(EmployeeRow, row.employee_id)
    if kind == "extra":
        what = "hora extra" if row.kind == "overtime" else "otro trabajo"
        hours = f"{row.hours.normalize():f} h, " if row.hours is not None else ""
        return f"{what} de {employee.name} el {row.day:%d/%m/%Y}: {row.description} ({hours}{row.amount:.2f} €)"
    if kind == "note":
        return f"nota «{row.text}» de {employee.name} ({row.month:%Y-%m})"
    building = await session.get(BuildingRow, row.building_id)
    if kind == "fee":
        return f"cuota de {row.amount:.2f} € de {employee.name} en {building.name} ({row.month:%Y-%m})"
    return f"limpieza del {row.day.isoformat()} de {employee.name} en {building.name}"


def _sum_by_employee(table, user_id: str, month: date):
    """Subconsulta: suma de 'amount' por empleada en un mes (cuotas o notas)."""
    return (
        select(table.employee_id, func.sum(table.amount).label("amount"))
        .where(table.user_id == user_id, table.month == month)
        .group_by(table.employee_id)
        .subquery()
    )


# --- Nombres ---


_key = name_key  # vive en el dominio: el cuadrante PDF compara igual (Hito 16)


def _clean_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise InvalidCleaningData("El nombre no puede estar vacío.")
    return name


async def _by_name(session: AsyncSession, table, user_id: str) -> dict:
    rows = await session.scalars(select(table).where(table.user_id == user_id))
    return {_key(row.name): row for row in rows}


def _check_names_exist(cleanings, fees, notes, employees: dict, buildings: dict) -> None:
    missing: list[str] = []  # en orden de aparición y sin repetir
    seen: set[tuple[str, str]] = set()  # "Marta" y "marta" son el mismo nombre
    for kind, name, known in [
        *[("empleada", c.employee, employees) for c in cleanings],
        *[("edificio", c.building, buildings) for c in cleanings],
        *[("empleada", f.employee, employees) for f in fees],
        *[("edificio", f.building, buildings) for f in fees],
        *[("empleada", n.employee, employees) for n in notes],
    ]:
        if _key(name) not in known and (kind, _key(name)) not in seen:
            seen.add((kind, _key(name)))
            missing.append(f"{kind} «{name.strip()}»{_suggest(name, known)}")
    if missing:
        raise InvalidCleaningData(
            f"No existen: {', '.join(missing)}. Pregunta si hay que darlos de alta o si se refería a otro nombre."
        )


def _suggest(name: str, known: dict) -> str:
    """Nombres guardados parecidos a uno que no existe: " (¿quizá Sierri?)" o "".

    Una nota de voz puede convertir «Sierri» en «cierre»: así el modelo puede
    preguntar si se refería a ella. `known` es el de _by_name (solo esta cuenta).
    """
    close = difflib.get_close_matches(_key(name), list(known), n=3, cutoff=0.6)
    return f" (¿quizá {', '.join(known[k].name for k in close)}?)" if close else ""


# --- Limpiezas ---


def _cleaning_row(
    user_id: str,
    month: date,
    item: CleaningInput,
    building: BuildingRow,
    employee: EmployeeRow,
    number: int,
) -> CleaningRow:
    """Fila nueva, con lo que falte tomado del edificio."""
    prefix = f"Fila {number}"
    if item.day.replace(day=1) != month:
        raise InvalidCleaningData(
            f"{prefix}: la fecha {item.day:%d/%m/%Y} no es del mes {month:%m/%Y}."
        )

    pay_mode = item.pay_mode or building.default_pay_mode
    hourly_rate, amount = item.hourly_rate, item.amount
    # "is None" y no "or": un precio 0 es un valor válido.
    if pay_mode == "hourly" and hourly_rate is None:
        hourly_rate = _default_price(building, prefix)
    if pay_mode == "fixed" and amount is None:
        amount = _default_price(building, prefix)

    return CleaningRow(
        user_id=user_id,
        day=item.day,
        building_id=building.id,
        employee_id=employee.id,
        pay_mode=pay_mode,
        hours=item.hours,
        hourly_rate=hourly_rate,
        amount=amount,
        note=item.note,
    )


def _default_price(building: BuildingRow, prefix: str) -> Decimal:
    if building.default_price is None:
        raise InvalidCleaningData(
            f"{prefix}: el edificio «{building.name}» no tiene precio por defecto; indica el precio."
        )
    return building.default_price


async def _flush(session: AsyncSession, prefix: str) -> None:
    """Envía a Postgres lo pendiente y traduce el error a algo que entienda el modelo."""
    try:
        await session.flush()
    # Solo errores de los DATOS. Si se cae la conexión (OperationalError), el error
    # sigue su camino: no hay que pedir a la madre que corrija una fila buena.
    except (IntegrityError, DataError) as exc:
        detail = next(
            (text for name, text in _CONSTRAINT_MESSAGES.items() if name in str(exc.orig)),
            "no se puede guardar (algún valor no es válido)",
        )
        # from None: el error original lleva detalles internos que el modelo no necesita.
        raise InvalidCleaningData(f"{prefix}: {detail}.") from None


async def _missing_fee_warnings(session: AsyncSession, user_id: str, month: date) -> list[str]:
    """Empleadas con limpiezas mensuales en un edificio y sin cuota ese mes."""
    no_fee = ~exists().where(
        MonthlyFeeRow.month == month,
        MonthlyFeeRow.building_id == CleaningRow.building_id,
        MonthlyFeeRow.employee_id == CleaningRow.employee_id,
    )
    query = (
        select(EmployeeRow.name, BuildingRow.name)
        .select_from(CleaningRow)
        .join(EmployeeRow, EmployeeRow.id == CleaningRow.employee_id)
        .join(BuildingRow, BuildingRow.id == CleaningRow.building_id)
        .where(
            and_(
                CleaningRow.user_id == user_id,
                CleaningRow.pay_mode == "monthly",
                CleaningRow.day >= month,
                CleaningRow.day < _next_month(month),
                no_fee,
            )
        )
        .distinct()
        .order_by(EmployeeRow.name, BuildingRow.name)
    )
    rows = await session.execute(query)
    return [
        f"{employee} tiene limpiezas mensuales en «{building}» sin cuota."
        for employee, building in rows
    ]


# --- Meses ---


def _check_first_day(month: date) -> None:
    if month.day != 1:
        raise InvalidCleaningData("El mes se indica con su día 1 (por ejemplo 2027-01-01).")


def _next_month(month: date) -> date:
    if month.month == 12:
        return date(month.year + 1, 1, 1)
    return date(month.year, month.month + 1, 1)


# --- Fila → entidad del dominio ---


def _to_building(row: BuildingRow) -> Building:
    return Building(
        id=row.id,
        name=row.name,
        default_pay_mode=row.default_pay_mode,
        schedule=row.schedule,
        default_price=row.default_price,
    )


def _to_cleaning(row: CleaningRow) -> Cleaning:
    return Cleaning(
        id=row.id,
        day=row.day,
        building_id=row.building_id,
        employee_id=row.employee_id,
        pay_mode=row.pay_mode,
        hours=row.hours,
        hourly_rate=row.hourly_rate,
        amount=row.amount,
        note=row.note,
    )

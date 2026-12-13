"""Conexión con PostgreSQL (SQLAlchemy 2, asíncrono) y modelo de las tablas.

- engine (motor): gestiona las conexiones con Postgres (un "pool" reutilizable).
- session (sesión): una unidad de trabajo; se abre, se consulta/escribe y se hace commit.
- TaskRow: cómo es la tabla "tasks". NO sale de la capa de infraestructura:
  el resto del código trabaja con Task (dominio). Ver PostgresTaskStore.

Ver docs/conceptos/orm-sqlalchemy.md
"""

from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


_PROJECT_ROOT = Path(__file__).resolve().parents[2]  # donde está alembic.ini


class Base(DeclarativeBase):
    """Base de todos los modelos de tabla. Alembic la usa para comparar tablas."""


class TaskRow(Base):
    __tablename__ = "tasks"
    # La consulta más frecuente es "pendientes de esta usuaria".
    __table_args__ = (Index("ix_tasks_user_id_done", "user_id", "done"),)

    id: Mapped[int] = mapped_column(primary_key=True)  # autoincremental
    user_id: Mapped[str] = mapped_column(String)  # número de WhatsApp
    title: Mapped[str] = mapped_column(String)
    due_date: Mapped[date | None] = mapped_column(Date)
    due_time: Mapped[time | None] = mapped_column(Time)
    notes: Mapped[str | None] = mapped_column(Text)
    done: Mapped[bool] = mapped_column(server_default=false())
    # La pone Postgres al insertar (con zona horaria).
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageRow(Base):
    """Un mensaje del historial (Hito 7). Se guardan todos (opción B): al modelo
    solo le llegan los recientes, que elige PostgresConversationStore.recent()."""

    __tablename__ = "messages"
    __table_args__ = (
        # La propia base rechaza cualquier otro rol (defensa extra además del tipo Role).
        CheckConstraint("role IN ('user', 'assistant')", name="ck_messages_role"),
        # La consulta es siempre "los últimos de esta usuaria".
        Index("ix_messages_user_id_at", "user_id", "at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String)
    text: Mapped[str] = mapped_column(Text)
    # La pone Kompai (no now() de Postgres): es la hora que usa la regla de las 6 h.
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# --- Cuadrantes de limpieza (Hito 13) ---
# Ver docs/superpowers/specs/2026-12-10-base-de-datos-cuadrantes-design.md
# Todas las tablas llevan user_id: los datos de cada usuaria quedan separados.
# Las claves ajenas no llevan ondelete: Postgres impide por defecto borrar una
# empleada o un edificio que tenga historial.

_PAY_MODES = "('hourly', 'fixed', 'monthly')"
_MONEY = Numeric(10, 2)  # euros: nunca float
_HOURS = Numeric(5, 2)


class EmployeeRow(Base):
    __tablename__ = "employees"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_employees_user_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)


class BuildingRow(Base):
    __tablename__ = "buildings"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_buildings_user_name"),
        CheckConstraint(f"default_pay_mode IN {_PAY_MODES}", name="ck_buildings_default_pay_mode"),
        CheckConstraint(
            "default_price IS NULL OR default_price >= 0", name="ck_buildings_default_price"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    schedule: Mapped[str | None] = mapped_column(String)
    default_pay_mode: Mapped[str] = mapped_column(String)
    default_price: Mapped[Decimal | None] = mapped_column(_MONEY)


class CleaningRow(Base):
    """UNA empleada en UNA limpieza. Si van dos, son dos filas."""

    __tablename__ = "cleanings"
    __table_args__ = (
        CheckConstraint(f"pay_mode IN {_PAY_MODES}", name="ck_cleanings_pay_mode"),
        # Cada forma de pago lleva SOLO sus columnas de dinero.
        CheckConstraint(
            "(pay_mode = 'hourly' AND hours IS NOT NULL AND hourly_rate IS NOT NULL"
            " AND amount IS NULL)"
            " OR (pay_mode = 'fixed' AND amount IS NOT NULL AND hours IS NULL"
            " AND hourly_rate IS NULL)"
            " OR (pay_mode = 'monthly' AND hours IS NULL AND hourly_rate IS NULL"
            " AND amount IS NULL)",
            name="ck_cleanings_pay_fields",
        ),
        CheckConstraint(
            "(hours IS NULL OR hours > 0) AND (hourly_rate IS NULL OR hourly_rate >= 0)"
            " AND (amount IS NULL OR amount >= 0)",
            name="ck_cleanings_positive",
        ),
        # La misma foto procesada dos veces no duplica limpiezas.
        UniqueConstraint(
            "day", "building_id", "employee_id", name="uq_cleanings_day_building_employee"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String)
    day: Mapped[date] = mapped_column(Date)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    pay_mode: Mapped[str] = mapped_column(String)
    hours: Mapped[Decimal | None] = mapped_column(_HOURS)
    hourly_rate: Mapped[Decimal | None] = mapped_column(_MONEY)
    amount: Mapped[Decimal | None] = mapped_column(_MONEY)
    note: Mapped[str | None] = mapped_column(Text)


class MonthlyFeeRow(Base):
    """Cuota mensual de una empleada en un edificio (forma de pago 'monthly')."""

    __tablename__ = "monthly_fees"
    __table_args__ = (
        UniqueConstraint(
            "month", "building_id", "employee_id", name="uq_monthly_fees_month_building_employee"
        ),
        CheckConstraint("amount >= 0", name="ck_monthly_fees_amount"),
        CheckConstraint("EXTRACT(DAY FROM month) = 1", name="ck_monthly_fees_first_day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String)
    month: Mapped[date] = mapped_column(Date)  # siempre el día 1
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    amount: Mapped[Decimal] = mapped_column(_MONEY)


class EmployeeNoteRow(Base):
    """Observación; con importe (puede ser negativo) es un ajuste del mes."""

    __tablename__ = "employee_notes"
    __table_args__ = (
        CheckConstraint("EXTRACT(DAY FROM month) = 1", name="ck_employee_notes_first_day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    month: Mapped[date] = mapped_column(Date)  # siempre el día 1
    text: Mapped[str] = mapped_column(Text)
    amount: Mapped[Decimal | None] = mapped_column(_MONEY)


class ExtraWorkRow(Base):
    """Otro trabajo u hora extra de una empleada: fecha, motivo e importe (dado, no calculado)."""

    __tablename__ = "extra_work"
    __table_args__ = (
        CheckConstraint("kind IN ('other', 'overtime')", name="ck_extra_work_kind"),
        # Horas solo (y siempre) en las horas extra.
        CheckConstraint(
            "(kind = 'overtime' AND hours IS NOT NULL AND hours > 0)"
            " OR (kind = 'other' AND hours IS NULL)",
            name="ck_extra_work_hours",
        ),
        CheckConstraint("amount >= 0", name="ck_extra_work_amount"),
        Index("ix_extra_work_user_id_day", "user_id", "day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(String(200))
    hours: Mapped[Decimal | None] = mapped_column(_HOURS)
    amount: Mapped[Decimal] = mapped_column(_MONEY)


class CuadranteTemplateRow(Base):
    """Una versión de la plantilla del cuadrante (Hito 16). La vigente es la última."""

    __tablename__ = "cuadrante_templates"
    __table_args__ = (Index("ix_cuadrante_templates_user_id_id", "user_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32))
    html: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(String(200))  # qué cambió (lo dice el agente)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def make_engine(url: str) -> AsyncEngine:
    # pool_pre_ping: antes de usar una conexión del pool, comprueba que sigue viva
    # (p. ej. tras reiniciar el contenedor de Postgres).
    # hide_parameters: si una consulta falla, el error NO incluye los valores
    # (número de la usuaria, texto de la tarea) y así no acaban en el log.
    return create_async_engine(url, pool_pre_ping=True, hide_parameters=True)


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: tras el commit podemos seguir leyendo la fila
    # (para convertirla en Task) sin otra consulta.
    return async_sessionmaker(engine, expire_on_commit=False)


class DatabaseUnavailableError(RuntimeError):
    """No se puede hablar con PostgreSQL (al arrancar la app)."""


async def check_database(engine: AsyncEngine) -> None:
    """Comprueba la conexión y que las migraciones estén aplicadas.

    Mejor fallar al arrancar que con el mensaje de una usuaria.
    """
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        # El mensaje NO incluye la URL: lleva la contraseña.
        raise DatabaseUnavailableError(
            "No se puede conectar con PostgreSQL. ¿Está Docker Desktop abierto "
            "y la base arrancada (docker compose up -d)?"
        ) from exc

    # Alembic guarda en la tabla alembic_version la última migración aplicada.
    try:
        async with engine.connect() as conn:
            applied = await conn.scalar(text("SELECT version_num FROM alembic_version"))
    except Exception:
        applied = None  # la tabla no existe: la base nunca se ha migrado
    expected = _latest_migration()
    if applied != expected:
        raise DatabaseUnavailableError(
            f"La base de datos no está al día (aplicada: {applied}, última: {expected}). "
            "Ejecuta: uv run alembic upgrade head"
        )


def _latest_migration() -> str | None:
    """La última migración que existe en migrations/versions (la 'head')."""
    config = AlembicConfig(str(_PROJECT_ROOT / "alembic.ini"))
    return ScriptDirectory.from_config(config).get_current_head()

"""Conexión con PostgreSQL (SQLAlchemy 2, asíncrono) y modelo de las tablas.

- engine (motor): gestiona las conexiones con Postgres (un "pool" reutilizable).
- session (sesión): una unidad de trabajo; se abre, se consulta/escribe y se hace commit.
- TaskRow: cómo es la tabla "tasks". NO sale de la capa de infraestructura:
  el resto del código trabaja con Task (dominio). Ver PostgresTaskStore.

Ver docs/conceptos/orm-sqlalchemy.md
"""

from datetime import date, datetime, time
from pathlib import Path

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory

from sqlalchemy import CheckConstraint, Date, DateTime, Index, String, Text, Time, false, func, text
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

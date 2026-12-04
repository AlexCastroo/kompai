"""Conexión con PostgreSQL (SQLAlchemy 2, asíncrono) y modelo de las tablas.

- engine (motor): gestiona las conexiones con Postgres (un "pool" reutilizable).
- session (sesión): una unidad de trabajo; se abre, se consulta/escribe y se hace commit.
- TaskRow: cómo es la tabla "tasks". NO sale de la capa de infraestructura:
  el resto del código trabaja con Task (dominio). Ver PostgresTaskStore.

Ver docs/conceptos/orm-sqlalchemy.md
"""

from datetime import date, datetime, time

from sqlalchemy import Date, DateTime, Index, String, Text, Time, false, func, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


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


def make_engine(url: str) -> AsyncEngine:
    # pool_pre_ping: antes de usar una conexión del pool, comprueba que sigue viva
    # (p. ej. tras reiniciar el contenedor de Postgres).
    return create_async_engine(url, pool_pre_ping=True)


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: tras el commit podemos seguir leyendo la fila
    # (para convertirla en Task) sin otra consulta.
    return async_sessionmaker(engine, expire_on_commit=False)


class DatabaseUnavailableError(RuntimeError):
    """No se puede hablar con PostgreSQL (al arrancar la app)."""


async def check_database(engine: AsyncEngine) -> None:
    """Hace un SELECT 1. Mejor fallar al arrancar que con el mensaje de una usuaria."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        # El mensaje NO incluye la URL: lleva la contraseña.
        raise DatabaseUnavailableError(
            "No se puede conectar con PostgreSQL. ¿Está Docker Desktop abierto "
            "y la base arrancada (docker compose up -d)?"
        ) from exc

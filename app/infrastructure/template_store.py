"""Versiones de la plantilla del cuadrante en Postgres (Hito 16).

Cada edición guarda una fila nueva; la vigente es la última. Deshacer = borrar
la última. Sin ninguna, se usa la plantilla original del repositorio.
"""

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.db import CuadranteTemplateRow
from app.infrastructure.pdf_render import default_template


class PostgresTemplateStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def current(self, user_id: str) -> str:
        query = (
            select(CuadranteTemplateRow.html)
            .where(CuadranteTemplateRow.user_id == user_id)
            .order_by(CuadranteTemplateRow.id.desc())
            .limit(1)
        )
        async with self._sessions() as session:
            html = await session.scalar(query)
        return html if html is not None else default_template()

    async def save(self, user_id: str, html: str, note: str) -> int:
        """Guarda una versión nueva y devuelve cuántas tiene ya la usuaria."""
        async with self._sessions() as session, session.begin():
            session.add(CuadranteTemplateRow(user_id=user_id, html=html, note=note[:200]))
            await session.flush()
            return await session.scalar(
                select(func.count()).where(CuadranteTemplateRow.user_id == user_id)
            )

    async def undo(self, user_id: str) -> bool:
        """Borra la última versión. False si no había ninguna (sigue la original)."""
        last = (
            select(CuadranteTemplateRow.id)
            .where(CuadranteTemplateRow.user_id == user_id)
            .order_by(CuadranteTemplateRow.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        async with self._sessions() as session, session.begin():
            result = await session.execute(
                delete(CuadranteTemplateRow).where(CuadranteTemplateRow.id == last)
            )
            return result.rowcount > 0

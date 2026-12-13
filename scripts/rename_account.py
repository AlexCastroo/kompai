"""Pasa los datos guardados con un nombre (p. ej. tu número) a otro: la cuenta (Hito 11).

Antes del Hito 11 todo se guardaba con el número de WhatsApp. Ahora se guarda con
el nombre de la cuenta ("alex"), para que varios móviles compartan los mismos datos.

Uso (primero sin --yes: solo cuenta lo que cambiaría):
    uv run python -m scripts.rename_account 34600000001 alex
    uv run python -m scripts.rename_account 34600000001 alex --yes

En el VPS: kc run --rm app python -m scripts.rename_account ...

Todo en UNA transacción: o se cambian todas las tablas o ninguna. Se niega si la
cuenta nueva ya tiene datos (mezclaría dos personas).
"""

import argparse
import asyncio
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import ACCOUNT_NAME, get_settings
from app.infrastructure.db import make_engine, make_session_factory

# Todas las tablas con user_id (un test comprueba que no falta ninguna).
TABLES = (
    "tasks",
    "messages",
    "employees",
    "buildings",
    "cleanings",
    "monthly_fees",
    "employee_notes",
    "cuadrante_templates",
    "extra_work",
)


async def rename_account(
    sessions: async_sessionmaker[AsyncSession], old: str, new: str, apply: bool
) -> dict[str, int]:
    """Filas por tabla que pasan de `old` a `new`. Con apply=False no cambia nada."""
    if not ACCOUNT_NAME.fullmatch(new):
        raise ValueError(f"El nombre {new!r} no vale: solo a-z, 0-9, - y _ (máximo 32)")
    async with sessions() as session, session.begin():
        for table in TABLES:  # nombres fijos de arriba, nunca del usuario
            if await session.scalar(text(f"SELECT count(*) FROM {table} WHERE user_id = :u"), {"u": new}):
                raise ValueError(f"La cuenta {new!r} ya tiene datos (tabla {table}): no se mezclan")
        counts = {}
        for table in TABLES:
            if apply:
                result = await session.execute(
                    text(f"UPDATE {table} SET user_id = :new WHERE user_id = :old"), {"new": new, "old": old}
                )
                counts[table] = result.rowcount
            else:
                counts[table] = await session.scalar(
                    text(f"SELECT count(*) FROM {table} WHERE user_id = :u"), {"u": old}
                )
    return counts


async def main(old: str, new: str, apply: bool) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    engine = make_engine(get_settings().database_url.get_secret_value())
    try:
        counts = await rename_account(make_session_factory(engine), old, new, apply)
    except ValueError as exc:
        raise SystemExit(f"❌ {exc}") from exc
    finally:
        await engine.dispose()
    for table, n in counts.items():
        print(f"  {table}: {n}")
    if apply:
        print(f"✅ Hecho: {sum(counts.values())} filas pasan a la cuenta {new!r}.")
    else:
        print(f"Sin cambios. Para aplicarlo, repite con --yes ({sum(counts.values())} filas).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pasa los datos de un nombre (número) a una cuenta.")
    parser.add_argument("old", help="Nombre actual de los datos (p. ej. tu número, sin '+')")
    parser.add_argument("new", help="Nombre de la cuenta en KOMPAI_ACCOUNTS (p. ej. alex)")
    parser.add_argument("--yes", action="store_true", help="Aplicar el cambio (sin esto, solo cuenta)")
    args = parser.parse_args()
    asyncio.run(main(args.old, args.new, args.yes))

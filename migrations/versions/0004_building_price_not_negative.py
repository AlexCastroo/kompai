"""building price not negative

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """El precio por defecto de un edificio no puede ser negativo (escrita a mano:
    autogenerate no detecta restricciones CHECK nuevas)."""
    op.create_check_constraint(
        "ck_buildings_default_price",
        "buildings",
        "default_price IS NULL OR default_price >= 0",
    )


def downgrade() -> None:
    """Deshace upgrade(): quita la restricción."""
    op.drop_constraint("ck_buildings_default_price", "buildings", type_="check")

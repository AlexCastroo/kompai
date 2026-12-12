"""create cuadrante_templates

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Versiones de la plantilla del cuadrante (Hito 16): una fila por versión."""
    op.create_table(
        "cuadrante_templates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("html", sa.Text(), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_cuadrante_templates_user_id_id", "cuadrante_templates", ["user_id", "id"])


def downgrade() -> None:
    """Deshace upgrade(): borra la tabla (y su índice)."""
    op.drop_index("ix_cuadrante_templates_user_id_id", table_name="cuadrante_templates")
    op.drop_table("cuadrante_templates")

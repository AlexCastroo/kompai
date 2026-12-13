"""create extra_work

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-13

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Horas extra y otros trabajos: fecha, motivo, horas (solo horas extra) e importe."""
    op.create_table(
        "extra_work",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.Column("hours", sa.Numeric(5, 2), nullable=True),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.CheckConstraint("kind IN ('other', 'overtime')", name="ck_extra_work_kind"),
        sa.CheckConstraint(
            "(kind = 'overtime' AND hours IS NOT NULL AND hours > 0) OR (kind = 'other' AND hours IS NULL)",
            name="ck_extra_work_hours",
        ),
        sa.CheckConstraint("amount >= 0", name="ck_extra_work_amount"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_extra_work_user_id_day", "extra_work", ["user_id", "day"])


def downgrade() -> None:
    """Deshace upgrade(): borra la tabla (y su índice)."""
    op.drop_index("ix_extra_work_user_id_day", table_name="extra_work")
    op.drop_table("extra_work")

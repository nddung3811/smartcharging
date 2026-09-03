"""remove vehicle default target SoC and note

Revision ID: c5e7a9b1d3f4
Revises: b3d5f7a9c1e2
Create Date: 2026-08-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5e7a9b1d3f4"
down_revision: str | None = "b3d5f7a9c1e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_vehicles_default_target_soc_range"),
        "vehicles",
        type_="check",
    )
    op.drop_column("vehicles", "default_target_soc")
    op.drop_column("vehicles", "note")


def downgrade() -> None:
    op.add_column(
        "vehicles",
        sa.Column("note", sa.Text(), nullable=True),
    )
    op.add_column(
        "vehicles",
        sa.Column(
            "default_target_soc",
            sa.Numeric(5, 2),
            nullable=False,
            server_default="80.00",
        ),
    )
    op.create_check_constraint(
        op.f("ck_vehicles_default_target_soc_range"),
        "vehicles",
        "default_target_soc > 0 AND default_target_soc <= 100",
    )

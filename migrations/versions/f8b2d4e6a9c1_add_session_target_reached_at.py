"""add session target reached timestamp

Revision ID: f8b2d4e6a9c1
Revises: e7a9c1d3f5b7
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f8b2d4e6a9c1"
down_revision: str | None = "e7a9c1d3f5b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "charging_sessions",
        sa.Column("target_reached_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("charging_sessions", "target_reached_at")

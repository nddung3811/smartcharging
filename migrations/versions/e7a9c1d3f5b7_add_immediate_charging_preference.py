"""add immediate charging preference

Revision ID: e7a9c1d3f5b7
Revises: d4f6a8b1c2e3
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7a9c1d3f5b7"
down_revision: str | None = "d4f6a8b1c2e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "charging_requests",
        sa.Column("charge_immediately", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.drop_column("charging_requests", "charge_immediately")

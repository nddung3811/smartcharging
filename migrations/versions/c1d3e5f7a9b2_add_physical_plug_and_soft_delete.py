"""add physical plug state, station soft-delete, and remove vehicle cosmetics

Revision ID: c1d3e5f7a9b2
Revises: a2c4e6f8b1d3
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1d3e5f7a9b2"
down_revision: str | None = "a2c4e6f8b1d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "charging_sessions",
        sa.Column("plugged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        """
        UPDATE charging_sessions
        SET plugged_at = COALESCE(started_at, created_at)
        WHERE status <> 'starting'
        """
    )
    op.add_column(
        "charging_stations",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_charging_stations_deleted_at",
        "charging_stations",
        ["deleted_at"],
    )
    op.drop_column("vehicles", "color")
    op.drop_column("vehicles", "name")


def downgrade() -> None:
    op.add_column("vehicles", sa.Column("name", sa.String(length=100), nullable=True))
    op.add_column("vehicles", sa.Column("color", sa.String(length=50), nullable=True))
    op.drop_index("ix_charging_stations_deleted_at", table_name="charging_stations")
    op.drop_column("charging_stations", "deleted_at")
    op.drop_column("charging_sessions", "plugged_at")

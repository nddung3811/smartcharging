"""add proactive approval context

Revision ID: a2c4e6f8b1d3
Revises: f8b2d4e6a9c1
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a2c4e6f8b1d3"
down_revision: str | None = "f8b2d4e6a9c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("approval_requests", sa.Column("station_id", sa.UUID(), nullable=True))
    op.add_column("approval_requests", sa.Column("conversation_id", sa.UUID(), nullable=True))
    op.add_column(
        "approval_requests",
        sa.Column("trigger_source", sa.String(length=20), server_default="user", nullable=False),
    )
    op.add_column(
        "approval_requests", sa.Column("trigger_reason", sa.String(length=100), nullable=True)
    )
    op.add_column(
        "approval_requests",
        sa.Column("trigger_context", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_foreign_key(
        "fk_approval_requests_station_id_charging_stations",
        "approval_requests",
        "charging_stations",
        ["station_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_approval_requests_conversation_id_conversations",
        "approval_requests",
        "conversations",
        ["conversation_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_approval_requests_station_id", "approval_requests", ["station_id"])
    op.create_index(
        "ix_approval_requests_conversation_id", "approval_requests", ["conversation_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_approval_requests_conversation_id", table_name="approval_requests")
    op.drop_index("ix_approval_requests_station_id", table_name="approval_requests")
    op.drop_constraint(
        "fk_approval_requests_conversation_id_conversations",
        "approval_requests",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_approval_requests_station_id_charging_stations",
        "approval_requests",
        type_="foreignkey",
    )
    op.drop_column("approval_requests", "trigger_context")
    op.drop_column("approval_requests", "trigger_reason")
    op.drop_column("approval_requests", "trigger_source")
    op.drop_column("approval_requests", "conversation_id")
    op.drop_column("approval_requests", "station_id")

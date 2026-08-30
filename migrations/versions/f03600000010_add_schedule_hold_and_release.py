"""Add durable reservation hold and release audit fields.

Revision ID: f03600000010
Revises: f03600000009
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f03600000010"
down_revision: str | None = "f03600000009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE charging_session_status " "ADD VALUE IF NOT EXISTS 'released' AFTER 'starting'")
    op.add_column(
        "charging_schedules",
        sa.Column("arrival_due_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "charging_schedules",
        sa.Column("hold_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "charging_schedules",
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "charging_schedules",
        sa.Column("release_reason", sa.String(length=40), nullable=True),
    )
    op.execute(
        """
        UPDATE charging_schedules
        SET arrival_due_at = planned_start_time,
            hold_until = planned_start_time + INTERVAL '15 minutes'
        WHERE arrival_due_at IS NULL OR hold_until IS NULL
        """
    )
    op.alter_column("charging_schedules", "arrival_due_at", nullable=False)
    op.alter_column("charging_schedules", "hold_until", nullable=False)
    op.create_check_constraint(
        "valid_schedule_hold_window",
        "charging_schedules",
        "hold_until > arrival_due_at",
    )
    op.create_check_constraint(
        "schedule_release_audit_complete",
        "charging_schedules",
        "(released_at IS NULL AND release_reason IS NULL) OR "
        "(released_at IS NOT NULL AND release_reason IS NOT NULL)",
    )
    op.create_index(
        "ix_charging_schedules_status_hold_until",
        "charging_schedules",
        ["status", "hold_until"],
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE charging_sessions
        SET status = 'stopped'
        WHERE status = 'released'
        """
    )
    op.drop_index(
        "ix_charging_schedules_status_hold_until",
        table_name="charging_schedules",
    )
    op.drop_constraint(
        "schedule_release_audit_complete",
        "charging_schedules",
        type_="check",
    )
    op.drop_constraint(
        "valid_schedule_hold_window",
        "charging_schedules",
        type_="check",
    )
    op.drop_column("charging_schedules", "release_reason")
    op.drop_column("charging_schedules", "released_at")
    op.drop_column("charging_schedules", "hold_until")
    op.drop_column("charging_schedules", "arrival_due_at")

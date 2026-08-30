"""Add durable idempotency and ordering metadata to charger telemetry.

Revision ID: f03600000009
Revises: f03600000008
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f03600000009"
down_revision: str | None = "f03600000008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("ix_charger_telemetry_charger_measured_at", table_name="charger_telemetry")
    op.drop_index("ix_charger_telemetry_session_measured_at", table_name="charger_telemetry")
    op.alter_column("charger_telemetry", "measured_at", new_column_name="occurred_at")
    op.add_column("charger_telemetry", sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.add_column("charger_telemetry", sa.Column("source", sa.String(length=50), nullable=True))
    op.add_column("charger_telemetry", sa.Column("source_event_id", sa.String(length=120), nullable=True))
    op.add_column("charger_telemetry", sa.Column("processing_status", sa.String(length=40), nullable=True))
    op.add_column("charger_telemetry", sa.Column("processing_reason", sa.String(length=160), nullable=True))
    op.execute(
        """
        UPDATE charger_telemetry
        SET source = 'legacy',
            source_event_id = 'legacy:' || id::text,
            processing_status = 'applied_legacy',
            raw_payload = COALESCE(raw_payload, '{}'::jsonb)
        """
    )
    op.alter_column("charger_telemetry", "source", nullable=False)
    op.alter_column("charger_telemetry", "source_event_id", nullable=False)
    op.alter_column(
        "charger_telemetry",
        "processing_status",
        nullable=False,
        server_default="pending",
    )
    op.alter_column(
        "charger_telemetry",
        "raw_payload",
        existing_type=postgresql.JSONB(astext_type=sa.Text()),
        nullable=False,
        server_default=sa.text("'{}'::jsonb"),
    )
    op.create_unique_constraint(
        "uq_charger_telemetry_source_event",
        "charger_telemetry",
        ["source", "source_event_id"],
    )
    op.create_index(
        "ix_charger_telemetry_charger_occurred_at",
        "charger_telemetry",
        ["charger_id", "occurred_at"],
    )
    op.create_index(
        "ix_charger_telemetry_session_occurred_at",
        "charger_telemetry",
        ["charging_session_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_charger_telemetry_session_occurred_at", table_name="charger_telemetry")
    op.drop_index("ix_charger_telemetry_charger_occurred_at", table_name="charger_telemetry")
    op.drop_constraint("uq_charger_telemetry_source_event", "charger_telemetry", type_="unique")
    op.alter_column(
        "charger_telemetry",
        "raw_payload",
        existing_type=postgresql.JSONB(astext_type=sa.Text()),
        nullable=True,
        server_default=None,
    )
    op.drop_column("charger_telemetry", "processing_reason")
    op.drop_column("charger_telemetry", "processing_status")
    op.drop_column("charger_telemetry", "source_event_id")
    op.drop_column("charger_telemetry", "source")
    op.drop_column("charger_telemetry", "received_at")
    op.alter_column("charger_telemetry", "occurred_at", new_column_name="measured_at")
    op.create_index(
        "ix_charger_telemetry_session_measured_at",
        "charger_telemetry",
        ["charging_session_id", "measured_at"],
    )
    op.create_index(
        "ix_charger_telemetry_charger_measured_at",
        "charger_telemetry",
        ["charger_id", "measured_at"],
    )

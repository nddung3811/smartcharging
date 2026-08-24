"""Create durable reservation, charging, notification, and outbox state.

Revision ID: 20260824_0006
Revises: 20260824_0005
Create Date: 2026-08-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260824_0006"
down_revision: str | None = "20260824_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reservations",
        sa.Column("reservation_id", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("driver_session_id", sa.String(length=64), nullable=False),
        sa.Column("offer_id", sa.String(length=100), nullable=False),
        sa.Column("station_id", sa.String(length=80), nullable=False),
        sa.Column("charger_id", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("arrival_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hold_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("release_reason", sa.String(length=80), nullable=True),
        sa.Column("source_version", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["request_id"], ["product_requests.request_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["driver_session_id"], ["driver_sessions.session_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["offer_id"], ["recommendation_offers.offer_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("reservation_id"),
        sa.UniqueConstraint("request_id", "status", name="uq_reservations_request_status"),
    )
    op.create_index("ix_reservations_driver_status", "reservations", ["driver_session_id", "status"])
    op.create_index("ix_reservations_station_status", "reservations", ["station_id", "status"])
    op.create_index("ix_reservations_due", "reservations", ["status", "hold_until"])

    op.create_table(
        "charging_sessions",
        sa.Column("charging_session_id", sa.String(length=64), nullable=False),
        sa.Column("reservation_id", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("driver_session_id", sa.String(length=64), nullable=False),
        sa.Column("station_id", sa.String(length=80), nullable=False),
        sa.Column("charger_id", sa.String(length=100), nullable=True),
        sa.Column("connector_type", sa.String(length=40), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=32), nullable=False),
        sa.Column("required_energy_kwh", sa.Float(), nullable=False),
        sa.Column("delivered_energy_kwh", sa.Float(), nullable=False),
        sa.Column("remaining_energy_kwh", sa.Float(), nullable=False),
        sa.Column("current_power_kw", sa.Float(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("estimated_completion_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("departed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("eta_reason_code", sa.String(length=80), nullable=True),
        sa.Column("eta_confidence", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["reservation_id"], ["reservations.reservation_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["request_id"], ["product_requests.request_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["driver_session_id"], ["driver_sessions.session_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("charging_session_id"),
        sa.UniqueConstraint("reservation_id", name="uq_charging_sessions_reservation"),
    )
    op.create_index("ix_charging_sessions_driver_status", "charging_sessions", ["driver_session_id", "status"])
    op.create_index("ix_charging_sessions_station_status", "charging_sessions", ["station_id", "status"])

    op.create_table(
        "charging_observations",
        sa.Column("observation_id", sa.String(length=64), nullable=False),
        sa.Column("charging_session_id", sa.String(length=64), nullable=False),
        sa.Column("source_event_id", sa.String(length=120), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_energy_kwh", sa.Float(), nullable=False),
        sa.Column("remaining_energy_kwh", sa.Float(), nullable=False),
        sa.Column("power_kw", sa.Float(), nullable=True),
        sa.Column("charger_status", sa.String(length=40), nullable=False),
        sa.Column("source_kind", sa.String(length=32), nullable=False),
        sa.Column("provenance", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["charging_session_id"], ["charging_sessions.charging_session_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("observation_id"),
        sa.UniqueConstraint("charging_session_id", "source_event_id", name="uq_charging_observations_source_event"),
    )
    op.create_index("ix_charging_observations_session_observed", "charging_observations", ["charging_session_id", "observed_at"])

    op.create_table(
        "user_notifications",
        sa.Column("notification_id", sa.String(length=64), nullable=False),
        sa.Column("driver_session_id", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("reservation_id", sa.String(length=64), nullable=True),
        sa.Column("charging_session_id", sa.String(length=64), nullable=True),
        sa.Column("notification_type", sa.String(length=80), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("action_payload", sa.JSON(), nullable=False),
        sa.Column("fact_bundle", sa.JSON(), nullable=False),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("render_mode", sa.String(length=20), nullable=False),
        sa.Column("deduplication_key", sa.String(length=180), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["driver_session_id"], ["driver_sessions.session_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["request_id"], ["product_requests.request_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reservation_id"], ["reservations.reservation_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["charging_session_id"], ["charging_sessions.charging_session_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("notification_id"),
        sa.UniqueConstraint("deduplication_key", name="uq_user_notifications_deduplication_key"),
    )
    op.create_index("ix_user_notifications_inbox", "user_notifications", ["driver_session_id", "status", "created_at"])
    op.create_index("ix_user_notifications_due", "user_notifications", ["status", "scheduled_for"])

    op.create_table(
        "outbox_events",
        sa.Column("outbox_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("aggregate_type", sa.String(length=40), nullable=False),
        sa.Column("aggregate_id", sa.String(length=80), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("deduplication_key", sa.String(length=180), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("outbox_id"),
        sa.UniqueConstraint("deduplication_key", name="uq_outbox_events_deduplication_key"),
    )
    op.create_index("ix_outbox_events_claim", "outbox_events", ["status", "available_at", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_outbox_events_claim", table_name="outbox_events")
    op.drop_table("outbox_events")
    op.drop_index("ix_user_notifications_due", table_name="user_notifications")
    op.drop_index("ix_user_notifications_inbox", table_name="user_notifications")
    op.drop_table("user_notifications")
    op.drop_index("ix_charging_observations_session_observed", table_name="charging_observations")
    op.drop_table("charging_observations")
    op.drop_index("ix_charging_sessions_station_status", table_name="charging_sessions")
    op.drop_index("ix_charging_sessions_driver_status", table_name="charging_sessions")
    op.drop_table("charging_sessions")
    op.drop_index("ix_reservations_due", table_name="reservations")
    op.drop_index("ix_reservations_station_status", table_name="reservations")
    op.drop_index("ix_reservations_driver_status", table_name="reservations")
    op.drop_table("reservations")

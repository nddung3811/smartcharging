"""Add audit records for verified optimization executions.

Revision ID: f03600000011
Revises: f03600000010
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f03600000011"
down_revision: str | None = "f03600000010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "optimization_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trigger_reason", sa.String(length=50), nullable=False),
        sa.Column("input_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("network_snapshot_version", sa.Text(), nullable=True),
        sa.Column("objective_version", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("solver_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result_summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed', 'infeasible', 'unresolved')",
            name="status_valid",
        ),
        sa.ForeignKeyConstraint(["request_id"], ["charging_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_optimization_runs_user_created", "optimization_runs", ["user_id", "created_at"])
    op.create_index("ix_optimization_runs_request_created", "optimization_runs", ["request_id", "created_at"])
    op.create_index("ix_optimization_runs_input_hash", "optimization_runs", ["input_hash"])
    op.add_column("verified_offers", sa.Column("optimization_run_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_verified_offers_optimization_run_id_optimization_runs",
        "verified_offers",
        "optimization_runs",
        ["optimization_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_verified_offers_optimization_run_id", "verified_offers", ["optimization_run_id"])


def downgrade() -> None:
    op.drop_index("ix_verified_offers_optimization_run_id", table_name="verified_offers")
    op.drop_constraint(
        "fk_verified_offers_optimization_run_id_optimization_runs",
        "verified_offers",
        type_="foreignkey",
    )
    op.drop_column("verified_offers", "optimization_run_id")
    op.drop_index("ix_optimization_runs_input_hash", table_name="optimization_runs")
    op.drop_index("ix_optimization_runs_request_created", table_name="optimization_runs")
    op.drop_index("ix_optimization_runs_user_created", table_name="optimization_runs")
    op.drop_table("optimization_runs")

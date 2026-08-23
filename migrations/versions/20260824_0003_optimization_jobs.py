"""Create durable optimization jobs, runs, offers, and policy results.

Revision ID: 20260824_0003
Revises: 20260824_0002
Create Date: 2026-08-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260824_0003"
down_revision: str | None = "20260824_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "optimization_jobs",
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("trigger_event_id", sa.String(length=80), nullable=False),
        sa.Column("reason", sa.String(length=80), nullable=False),
        sa.Column("deduplication_key", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("worker_id", sa.String(length=100), nullable=True),
        sa.Column("input_snapshot_hash", sa.String(length=64), nullable=True),
        sa.Column("last_error_code", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["request_id"], ["product_requests.request_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("job_id"),
        sa.UniqueConstraint("deduplication_key", name="uq_optimization_jobs_deduplication_key"),
    )
    op.create_index("ix_optimization_jobs_claim", "optimization_jobs", ["status", "available_at", "created_at"])
    op.create_index("ix_optimization_jobs_request_id", "optimization_jobs", ["request_id"])
    op.create_table(
        "optimization_runs",
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("trigger_reason", sa.String(length=80), nullable=False),
        sa.Column("network_snapshot_version", sa.String(length=80), nullable=False),
        sa.Column("input_snapshot", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("objective_version", sa.String(length=80), nullable=False),
        sa.Column("solver_metadata", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["job_id"], ["optimization_jobs.job_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["request_id"], ["product_requests.request_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("run_id"),
    )
    op.create_index("ix_optimization_runs_job_id", "optimization_runs", ["job_id"])
    op.create_index("ix_optimization_runs_network_snapshot_version", "optimization_runs", ["network_snapshot_version"])
    op.create_index("ix_optimization_runs_request_id", "optimization_runs", ["request_id"])
    op.create_table(
        "recommendation_offers",
        sa.Column("offer_id", sa.String(length=100), nullable=False),
        sa.Column("optimization_run_id", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("station_id", sa.String(length=80), nullable=False),
        sa.Column("charger_id", sa.String(length=100), nullable=True),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("source_version", sa.String(length=160), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidation_reason", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["optimization_run_id"], ["optimization_runs.run_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["request_id"], ["product_requests.request_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("offer_id"),
        sa.UniqueConstraint("optimization_run_id", "request_id", "station_id", name="uq_offer_run_request_station"),
    )
    op.create_index("ix_recommendation_offers_current", "recommendation_offers", ["request_id", "invalidated_at", "rank"])
    op.create_index("ix_recommendation_offers_optimization_run_id", "recommendation_offers", ["optimization_run_id"])
    op.create_index("ix_recommendation_offers_station_id", "recommendation_offers", ["station_id"])
    op.create_table(
        "policy_run_results",
        sa.Column("result_id", sa.String(length=80), nullable=False),
        sa.Column("optimization_run_id", sa.String(length=64), nullable=False),
        sa.Column("network_snapshot_version", sa.String(length=80), nullable=False),
        sa.Column("policy_id", sa.String(length=80), nullable=False),
        sa.Column("policy_version", sa.String(length=80), nullable=False),
        sa.Column("request_denominator", sa.Integer(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["optimization_run_id"], ["optimization_runs.run_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("result_id"),
        sa.UniqueConstraint("optimization_run_id", "policy_id", name="uq_policy_result_run_policy"),
    )
    op.create_index("ix_policy_run_results_network_snapshot_version", "policy_run_results", ["network_snapshot_version"])
    op.create_index("ix_policy_run_results_optimization_run_id", "policy_run_results", ["optimization_run_id"])


def downgrade() -> None:
    op.drop_index("ix_policy_run_results_optimization_run_id", table_name="policy_run_results")
    op.drop_index("ix_policy_run_results_network_snapshot_version", table_name="policy_run_results")
    op.drop_table("policy_run_results")
    op.drop_index("ix_recommendation_offers_station_id", table_name="recommendation_offers")
    op.drop_index("ix_recommendation_offers_optimization_run_id", table_name="recommendation_offers")
    op.drop_index("ix_recommendation_offers_current", table_name="recommendation_offers")
    op.drop_table("recommendation_offers")
    op.drop_index("ix_optimization_runs_request_id", table_name="optimization_runs")
    op.drop_index("ix_optimization_runs_network_snapshot_version", table_name="optimization_runs")
    op.drop_index("ix_optimization_runs_job_id", table_name="optimization_runs")
    op.drop_table("optimization_runs")
    op.drop_index("ix_optimization_jobs_request_id", table_name="optimization_jobs")
    op.drop_index("ix_optimization_jobs_claim", table_name="optimization_jobs")
    op.drop_table("optimization_jobs")

"""add vehicle connector and optimize idempotency

Revision ID: b91d6f8a2c10
Revises: 20857eee4900
Create Date: 2026-08-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b91d6f8a2c10"
down_revision: str | Sequence[str] | None = "20857eee4900"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    connector_type = postgresql.ENUM(
        "type_2",
        "ccs2",
        "chademo",
        "gb_t",
        "other",
        name="connector_type",
        create_type=False,
    )
    op.add_column(
        "vehicles",
        sa.Column(
            "connector_type",
            connector_type,
            server_default="type_2",
            nullable=False,
        ),
    )
    op.add_column(
        "charging_schedules",
        sa.Column("idempotency_key", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_unique_constraint(
        "uq_charging_schedules_request_idempotency_key",
        "charging_schedules",
        ["request_id", "idempotency_key"],
    )


def downgrade() -> None:
    op.drop_column("approval_requests", "executed_at")
    op.drop_constraint(
        "uq_charging_schedules_request_idempotency_key",
        "charging_schedules",
        type_="unique",
    )
    op.drop_column("charging_schedules", "idempotency_key")
    op.drop_column("vehicles", "connector_type")

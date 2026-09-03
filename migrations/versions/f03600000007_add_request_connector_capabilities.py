"""add immutable charging request connector capabilities

Revision ID: f03600000007
Revises: f03600000006
Create Date: 2026-08-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f03600000007"
down_revision: str | Sequence[str] | None = "f03600000006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "charging_requests",
        sa.Column("connector_capabilities", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.execute(
        """
        UPDATE charging_requests AS request
        SET connector_capabilities = jsonb_build_array(
            jsonb_build_object(
                'connector_type', vehicle.connector_type::text,
                'max_power_kw', vehicle.max_charging_power_kw::text
            )
        )
        FROM vehicles AS vehicle
        WHERE request.vehicle_id = vehicle.id
          AND request.connector_capabilities IS NULL
        """
    )
    op.alter_column("charging_requests", "connector_capabilities", nullable=False)
    op.create_check_constraint(
        "connector_capabilities_non_empty_array",
        "charging_requests",
        "jsonb_typeof(connector_capabilities) = 'array' AND jsonb_array_length(connector_capabilities) > 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "connector_capabilities_non_empty_array",
        "charging_requests",
        type_="check",
    )
    op.drop_column("charging_requests", "connector_capabilities")

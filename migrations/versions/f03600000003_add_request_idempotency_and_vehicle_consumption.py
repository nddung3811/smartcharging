"""add request idempotency and vehicle consumption

Revision ID: f03600000003
Revises: f03600000002
Create Date: 2026-08-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f03600000003"
down_revision: str | Sequence[str] | None = "f03600000002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "charging_requests",
        sa.Column("idempotency_key", sa.String(length=100), nullable=True),
    )
    op.create_index(
        "uq_charging_requests_user_idempotency_key",
        "charging_requests",
        ["user_id", "idempotency_key"],
        unique=True,
    )

    op.add_column(
        "vehicle_models",
        sa.Column(
            "energy_consumption_kwh_per_100_km",
            sa.Numeric(7, 2),
            server_default="20",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "energy_consumption_positive",
        "vehicle_models",
        "energy_consumption_kwh_per_100_km > 0",
    )
    op.add_column(
        "vehicles",
        sa.Column(
            "energy_consumption_kwh_per_100_km",
            sa.Numeric(7, 2),
            server_default="20",
            nullable=False,
        ),
    )
    op.execute(
        """
        UPDATE vehicles AS vehicle
        SET energy_consumption_kwh_per_100_km = model.energy_consumption_kwh_per_100_km
        FROM vehicle_models AS model
        WHERE vehicle.vehicle_model_id = model.id
        """
    )
    op.create_check_constraint(
        "energy_consumption_positive",
        "vehicles",
        "energy_consumption_kwh_per_100_km > 0",
    )


def downgrade() -> None:
    op.drop_constraint("energy_consumption_positive", "vehicles", type_="check")
    op.drop_column("vehicles", "energy_consumption_kwh_per_100_km")
    op.drop_constraint("energy_consumption_positive", "vehicle_models", type_="check")
    op.drop_column("vehicle_models", "energy_consumption_kwh_per_100_km")
    op.drop_index(
        "uq_charging_requests_user_idempotency_key",
        table_name="charging_requests",
    )
    op.drop_column("charging_requests", "idempotency_key")

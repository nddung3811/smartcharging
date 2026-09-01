"""Add source and observation time for the last known vehicle SoC.

Revision ID: f03600000012
Revises: f03600000011
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f03600000012"
down_revision: str | Sequence[str] | None = "f03600000011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "vehicles",
        sa.Column("soc_observed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "vehicles",
        sa.Column("soc_source", sa.String(length=30), nullable=True),
    )
    op.create_check_constraint(
        "soc_source_valid",
        "vehicles",
        "soc_source IS NULL OR soc_source IN ('manual', 'charging_session', 'telemetry', 'simulator', 'legacy')",
    )
    op.execute(
        """
        UPDATE vehicles
        SET soc_observed_at = updated_at, soc_source = 'legacy'
        WHERE current_soc IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_constraint("soc_source_valid", "vehicles", type_="check")
    op.drop_column("vehicles", "soc_source")
    op.drop_column("vehicles", "soc_observed_at")

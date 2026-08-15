"""add resident station preferences

Revision ID: d2e4f6a8b0c1
Revises: c1d3e5f7a9b2
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d2e4f6a8b0c1"
down_revision: str | None = "c1d3e5f7a9b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "preferred_station_id",
            sa.UUID(),
            nullable=True,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "max_search_radius_km",
            sa.Numeric(5, 2),
            server_default="10",
            nullable=False,
        ),
    )
    op.create_foreign_key(
        "fk_users_preferred_station_id_charging_stations",
        "users",
        "charging_stations",
        ["preferred_station_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "user_max_search_radius_range",
        "users",
        "max_search_radius_km > 0 AND max_search_radius_km <= 10",
    )


def downgrade() -> None:
    op.drop_constraint(
        "user_max_search_radius_range",
        "users",
        type_="check",
    )
    op.drop_constraint(
        "fk_users_preferred_station_id_charging_stations",
        "users",
        type_="foreignkey",
    )
    op.drop_column("users", "max_search_radius_km")
    op.drop_column("users", "preferred_station_id")

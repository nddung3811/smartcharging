"""Set charging-request search radius default to 10 km.

Revision ID: f1a3c5e7b9d2
Revises: d2e4f6a8b0c1
"""

from alembic import op

revision: str = "f1a3c5e7b9d2"
down_revision: str | None = "d2e4f6a8b0c1"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE charging_requests "
        "SET max_search_radius_km = 10 "
        "WHERE max_search_radius_km > 10"
    )
    op.alter_column(
        "charging_requests",
        "max_search_radius_km",
        server_default="10",
    )
    op.create_check_constraint(
        "charging_request_max_search_radius_range",
        "charging_requests",
        "max_search_radius_km > 0 AND max_search_radius_km <= 10",
    )


def downgrade() -> None:
    op.drop_constraint(
        "charging_request_max_search_radius_range",
        "charging_requests",
        type_="check",
    )
    op.alter_column(
        "charging_requests",
        "max_search_radius_km",
        server_default="20",
    )

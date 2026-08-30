"""Preserve the coordinate precision present in station discovery source data.

Revision ID: f03600000008
Revises: f03600000007
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f03600000008"
down_revision: str | None = "f03600000007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "station_discovery_records",
        "latitude",
        existing_type=sa.Numeric(precision=9, scale=6),
        type_=sa.Numeric(precision=10, scale=7),
        existing_nullable=False,
    )
    op.alter_column(
        "station_discovery_records",
        "longitude",
        existing_type=sa.Numeric(precision=9, scale=6),
        type_=sa.Numeric(precision=10, scale=7),
        existing_nullable=False,
    )
    op.execute(
        """
        UPDATE station_discovery_records
        SET latitude = (raw_payload ->> 'lat')::numeric,
            longitude = (raw_payload ->> 'lng')::numeric
        """
    )


def downgrade() -> None:
    op.alter_column(
        "station_discovery_records",
        "longitude",
        existing_type=sa.Numeric(precision=10, scale=7),
        type_=sa.Numeric(precision=9, scale=6),
        existing_nullable=False,
    )
    op.alter_column(
        "station_discovery_records",
        "latitude",
        existing_type=sa.Numeric(precision=10, scale=7),
        type_=sa.Numeric(precision=9, scale=6),
        existing_nullable=False,
    )

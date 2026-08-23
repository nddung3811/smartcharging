"""Create durable real station catalog.

Revision ID: 20260824_0002
Revises: 20260824_0001
Create Date: 2026-08-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260824_0002"
down_revision: str | None = "20260824_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "station_catalog_snapshots",
        sa.Column("snapshot_version", sa.String(length=80), nullable=False),
        sa.Column("source_checksum", sa.String(length=64), nullable=False),
        sa.Column("source_name", sa.String(length=200), nullable=False),
        sa.Column("station_count", sa.Integer(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("snapshot_version"),
        sa.UniqueConstraint("source_checksum"),
    )
    op.create_table(
        "station_catalog",
        sa.Column("station_id", sa.String(length=80), nullable=False),
        sa.Column("snapshot_version", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("connector_types", sa.JSON(), nullable=False),
        sa.Column("charger_count", sa.Integer(), nullable=False),
        sa.Column("charger_power_kw", sa.Float(), nullable=False),
        sa.Column("site_power_kw", sa.Float(), nullable=False),
        sa.Column("province_code", sa.String(length=30), nullable=True),
        sa.Column("commune_name", sa.String(length=200), nullable=True),
        sa.Column("provenance", sa.Text(), nullable=False),
        sa.Column("config_src", sa.Text(), nullable=True),
        sa.Column("connector_provenance", sa.JSON(), nullable=True),
        sa.Column("operational_status", sa.String(length=40), nullable=False),
        sa.ForeignKeyConstraint(
            ["snapshot_version"], ["station_catalog_snapshots.snapshot_version"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("station_id"),
    )
    op.create_index("ix_station_catalog_coordinates", "station_catalog", ["latitude", "longitude"])
    op.create_index("ix_station_catalog_name", "station_catalog", ["name"])
    op.create_index("ix_station_catalog_province_code", "station_catalog", ["province_code"])
    op.create_index("ix_station_catalog_province_name", "station_catalog", ["province_code", "name"])
    op.create_index("ix_station_catalog_snapshot_version", "station_catalog", ["snapshot_version"])


def downgrade() -> None:
    op.drop_index("ix_station_catalog_snapshot_version", table_name="station_catalog")
    op.drop_index("ix_station_catalog_province_name", table_name="station_catalog")
    op.drop_index("ix_station_catalog_province_code", table_name="station_catalog")
    op.drop_index("ix_station_catalog_name", table_name="station_catalog")
    op.drop_index("ix_station_catalog_coordinates", table_name="station_catalog")
    op.drop_table("station_catalog")
    op.drop_table("station_catalog_snapshots")

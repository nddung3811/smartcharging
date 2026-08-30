"""Add provenance-preserving station discovery import tables.

Revision ID: f03600000006
Revises: f03600000005
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f03600000006"
down_revision: str | None = "f03600000005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "data_import_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_name", sa.String(length=80), nullable=False),
        sa.Column("dataset_version", sa.String(length=80), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("source_identity", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("capability_profile_version", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source_row_count", sa.Integer(), nullable=False),
        sa.Column("valid_row_count", sa.Integer(), nullable=False),
        sa.Column("rejected_row_count", sa.Integer(), nullable=False),
        sa.Column("report_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "rejected_row_count >= 0", name=op.f("ck_data_import_snapshots_rejected_row_count_non_negative")
        ),
        sa.CheckConstraint(
            "source_row_count >= 0", name=op.f("ck_data_import_snapshots_source_row_count_non_negative")
        ),
        sa.CheckConstraint("valid_row_count >= 0", name=op.f("ck_data_import_snapshots_valid_row_count_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_import_snapshots")),
        sa.UniqueConstraint(
            "dataset_name",
            "checksum_sha256",
            "capability_profile_version",
            name="uq_import_snapshot_dataset_checksum_profile",
        ),
        sa.UniqueConstraint(
            "dataset_name",
            "dataset_version",
            "capability_profile_version",
            name="uq_import_snapshot_dataset_version_profile",
        ),
    )
    op.create_table(
        "station_discovery_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_record_id", sa.String(length=100), nullable=False),
        sa.Column("station_code", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("operator", sa.String(length=120), nullable=True),
        sa.Column("province_code", sa.String(length=20), nullable=True),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("h3_r8", sa.String(length=20), nullable=True),
        sa.Column("raw_current_type", sa.String(length=20), nullable=True),
        sa.Column("raw_max_power_kw", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("raw_connector_count", sa.Integer(), nullable=False),
        sa.Column("raw_connector_types", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("vehicle_class", sa.String(length=30), nullable=True),
        sa.Column("source_status", sa.String(length=30), nullable=False),
        sa.Column("raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("capability_profile_version", sa.String(length=80), nullable=False),
        sa.Column("capability_profile_kind", sa.String(length=30), nullable=False),
        sa.Column("capability_connector_types", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("demo_site_power_kw", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("demo_equipment", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("capability_provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("promotion_status", sa.String(length=30), nullable=False),
        sa.Column("operational_station_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "demo_site_power_kw > 0", name=op.f("ck_station_discovery_records_demo_site_power_positive")
        ),
        sa.CheckConstraint(
            "latitude >= -90 AND latitude <= 90", name=op.f("ck_station_discovery_records_latitude_range")
        ),
        sa.CheckConstraint(
            "longitude >= -180 AND longitude <= 180", name=op.f("ck_station_discovery_records_longitude_range")
        ),
        sa.CheckConstraint(
            "raw_connector_count >= 0", name=op.f("ck_station_discovery_records_raw_connector_count_non_negative")
        ),
        sa.CheckConstraint(
            "raw_max_power_kw IS NULL OR raw_max_power_kw > 0",
            name=op.f("ck_station_discovery_records_raw_power_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["operational_station_id"],
            ["charging_stations.id"],
            name=op.f("fk_station_discovery_records_operational_station_id_charging_stations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["data_import_snapshots.id"],
            name=op.f("fk_station_discovery_records_snapshot_id_data_import_snapshots"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_station_discovery_records")),
        sa.UniqueConstraint("snapshot_id", "source_record_id", name="uq_discovery_snapshot_record"),
    )
    op.create_index(op.f("ix_station_discovery_records_h3_r8"), "station_discovery_records", ["h3_r8"], unique=False)
    op.create_index(
        op.f("ix_station_discovery_records_operational_station_id"),
        "station_discovery_records",
        ["operational_station_id"],
        unique=False,
    )
    op.create_index(
        "ix_discovery_snapshot_latitude_id",
        "station_discovery_records",
        ["snapshot_id", "latitude", "id"],
        unique=False,
    )
    op.create_index(
        "ix_discovery_snapshot_longitude_id",
        "station_discovery_records",
        ["snapshot_id", "longitude", "id"],
        unique=False,
    )
    op.create_index(
        "ix_discovery_snapshot_status_id",
        "station_discovery_records",
        ["snapshot_id", "source_status", "id"],
        unique=False,
    )
    op.create_index(
        "ix_discovery_capability_connectors_gin",
        "station_discovery_records",
        ["capability_connector_types"],
        unique=False,
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_discovery_capability_connectors_gin", table_name="station_discovery_records", postgresql_using="gin"
    )
    op.drop_index("ix_discovery_snapshot_status_id", table_name="station_discovery_records")
    op.drop_index("ix_discovery_snapshot_longitude_id", table_name="station_discovery_records")
    op.drop_index("ix_discovery_snapshot_latitude_id", table_name="station_discovery_records")
    op.drop_index(op.f("ix_station_discovery_records_operational_station_id"), table_name="station_discovery_records")
    op.drop_index(op.f("ix_station_discovery_records_h3_r8"), table_name="station_discovery_records")
    op.drop_table("station_discovery_records")
    op.drop_table("data_import_snapshots")

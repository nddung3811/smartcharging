"""replace legacy single-site/manual-start design with network domain

Revision ID: d4f6a8b1c2e3
Revises: c3a11e7d20f4
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d4f6a8b1c2e3"
down_revision: str | None = "c3a11e7d20f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_STATION_ID = "00000000-0000-4000-8000-000000000001"
LEGACY_VEHICLE_MODEL_ID = "00000000-0000-4000-8000-000000000002"
LEGACY_CHARGER_TYPE_ID = "00000000-0000-4000-8000-000000000003"


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM("draft", "published", "retired", name="catalog_status").create(bind, checkfirst=True)
    postgresql.ENUM("ac", "dc", name="charging_mode").create(bind, checkfirst=True)
    postgresql.ENUM("draft", "active", "inactive", "maintenance", name="station_status").create(bind, checkfirst=True)
    postgresql.ENUM(
        "available", "plugged", "occupied", "unavailable", "faulted", name="connector_status"
    ).create(bind, checkfirst=True)
    catalog_status = postgresql.ENUM("draft", "published", "retired", name="catalog_status", create_type=False)
    charging_mode = postgresql.ENUM("ac", "dc", name="charging_mode", create_type=False)
    station_status = postgresql.ENUM("draft", "active", "inactive", "maintenance", name="station_status", create_type=False)
    connector_status = postgresql.ENUM(
        "available", "plugged", "occupied", "unavailable", "faulted", name="connector_status", create_type=False
    )

    op.create_table(
        "vehicle_models",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("manufacturer", sa.String(80), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("variant", sa.String(80)),
        sa.Column("battery_capacity_kwh", sa.Numeric(8, 2), nullable=False),
        sa.Column("max_ac_power_kw", sa.Numeric(8, 2)),
        sa.Column("max_dc_power_kw", sa.Numeric(8, 2)),
        sa.Column("connector_types", postgresql.JSONB(), nullable=False),
        sa.Column("charging_efficiency", sa.Numeric(5, 4), nullable=False),
        sa.Column("source", sa.String(255), nullable=False),
        sa.Column("specification_version", sa.Integer(), nullable=False),
        sa.Column("status", catalog_status, nullable=False),
        sa.Column("metadata_json", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("code", "specification_version", name="uq_vehicle_model_version"),
    )
    op.create_index("ix_vehicle_models_code", "vehicle_models", ["code"])
    op.create_index("ix_vehicle_models_status", "vehicle_models", ["status"])

    op.create_table(
        "charger_types",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("charging_mode", charging_mode, nullable=False),
        sa.Column("rated_power_kw", sa.Numeric(8, 2), nullable=False),
        sa.Column("connector_count", sa.Integer(), nullable=False),
        sa.Column("connector_type", sa.String(30), nullable=False),
        sa.Column("connector_max_power_kw", sa.Numeric(8, 2), nullable=False),
        sa.Column("power_sharing_policy", postgresql.JSONB(), nullable=False),
        sa.Column("source", sa.String(255), nullable=False),
        sa.Column("specification_version", sa.Integer(), nullable=False),
        sa.Column("status", catalog_status, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("code", "specification_version", name="uq_charger_type_version"),
    )
    op.create_index("ix_charger_types_code", "charger_types", ["code"])
    op.create_index("ix_charger_types_status", "charger_types", ["status"])

    op.create_table(
        "charging_stations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(50), nullable=False, unique=True),
        sa.Column("provisioning_key", sa.String(100), unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("address", sa.String(255)),
        sa.Column("latitude", sa.Numeric(9, 6), nullable=False),
        sa.Column("longitude", sa.Numeric(9, 6), nullable=False),
        sa.Column("timezone", sa.String(50), nullable=False),
        sa.Column("status", station_status, nullable=False),
        sa.Column("grid_power_limit_kw", sa.Numeric(10, 2), nullable=False),
        sa.Column("reserved_power_kw", sa.Numeric(10, 2), nullable=False),
        sa.Column("operating_hours", postgresql.JSONB()),
        sa.Column("metadata_json", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_charging_stations_status", "charging_stations", ["status"])

    op.execute(
        sa.text("""
        INSERT INTO charging_stations
          (id, code, name, address, latitude, longitude, timezone, status,
           grid_power_limit_kw, reserved_power_kw)
        VALUES
          (CAST(:id AS uuid), 'LEGACY-SITE', 'Trạm mặc định đã chuyển đổi', NULL, 21.028511,
           105.804817, 'Asia/Ho_Chi_Minh', 'active',
           COALESCE((SELECT site_power_limit_kw FROM grid_configs WHERE is_active LIMIT 1), 1000),
           COALESCE((SELECT reserved_power_kw FROM grid_configs WHERE is_active LIMIT 1), 0))
        """).bindparams(id=DEFAULT_STATION_ID)
    )

    vehicle_rows = [
        ("VF2", "VF 2", "18.30", None, "24"), ("VF3", "VF 3", "18.64", None, "25"),
        ("VF5", "VF 5", "37.23", "6.6", "50"), ("VF6", "VF 6", "59.60", "7.2", "100"),
        ("VF7_ECO", "VF 7 Eco", "59.60", "7.2", "110"),
        ("VF7_PLUS", "VF 7 Plus", "70", "7.2", "110"),
        ("VF_MPV7", "VF MPV 7", "60.13", "7.4", "80"),
        ("VF8_ECO", "VF 8 Eco", "87.70", "11", "150"),
        ("VF8_PLUS", "VF 8 Plus", "87.70", "11", "150"),
        ("VF8_NEW", "VF 8 The All New", "60.13", "7.2", "100"),
        ("VF9_ECO", "VF 9 Eco", "106", "11", "250"),
        ("VF9_PLUS", "VF 9 Plus", "123", "11", "300"),
        ("MINIO_GREEN", "Minio Green", "18.30", "3.3", "12"),
        ("HERIO_GREEN", "Herio Green", "37.23", "6.6", "50"),
        ("NERIO_GREEN", "Nerio Green", "41.90", "6.6", "60"),
        ("LIMO_GREEN", "Limo Green", "60.13", "7.4", "80"),
    ]
    for index, (code, name, battery, ac, dc) in enumerate(vehicle_rows, start=100):
        connectors = '["ccs2", "type_2"]' if ac else '["ccs2"]'
        op.execute(
            sa.text("""
            INSERT INTO vehicle_models
              (id, code, manufacturer, display_name, battery_capacity_kwh,
               max_ac_power_kw, max_dc_power_kw, connector_types,
               charging_efficiency, source, specification_version, status)
            VALUES (CAST(:id AS uuid), :code, 'VinFast', :name,
                    CAST(:battery AS numeric), CAST(:ac AS numeric), CAST(:dc AS numeric),
                    CAST(:connectors AS jsonb), 0.9,
                    'vinfast_ev_charging_specs.md', 1, 'published')
            """).bindparams(
                id=f"00000000-0000-4000-8000-{index:012d}", code=code, name=name,
                battery=battery, ac=ac, dc=dc, connectors=connectors,
            )
        )
    op.execute(
        sa.text("""
        INSERT INTO vehicle_models
          (id, code, manufacturer, display_name, battery_capacity_kwh,
           max_ac_power_kw, max_dc_power_kw, connector_types,
           charging_efficiency, source, specification_version, status)
        VALUES (CAST(:id AS uuid), 'LEGACY_CUSTOM', 'Legacy', 'Xe đã chuyển đổi', 60, 11, 60,
                '["ccs2", "type_2"]', 0.9, 'migration', 1, 'retired')
        """).bindparams(id=LEGACY_VEHICLE_MODEL_ID)
    )

    charger_types = [
        ("00000000-0000-4000-8000-000000000201", "VF_DC_250_1", "Sạc siêu nhanh DC 250 kW", 250, 1),
        ("00000000-0000-4000-8000-000000000202", "VF_DC_150_2", "Sạc siêu nhanh DC 150 kW", 150, 2),
        ("00000000-0000-4000-8000-000000000203", "VF_DC_60_2", "Sạc nhanh DC 60 kW", 60, 2),
    ]
    for type_id, code, name, power, count in charger_types:
        op.execute(
            sa.text("""
            INSERT INTO charger_types
              (id, code, display_name, charging_mode, rated_power_kw,
               connector_count, connector_type, connector_max_power_kw,
               power_sharing_policy, source, specification_version, status)
            VALUES (CAST(:id AS uuid), :code, :name, 'dc', :power, :count, 'ccs2', :power,
                    CAST(:policy AS jsonb),
                    'vinfast_ev_charging_specs.md', 1, 'published')
            """).bindparams(
                id=type_id, code=code, name=name, power=power, count=count,
                policy=(
                    '{"strategy":"independent_per_connector",'
                    '"aggregate_limit_is_sum_of_connectors":true}'
                ),
            )
        )
    op.execute(
        sa.text("""
        INSERT INTO charger_types
          (id, code, display_name, charging_mode, rated_power_kw, connector_count,
           connector_type, connector_max_power_kw, power_sharing_policy, source,
           specification_version, status)
        VALUES (CAST(:id AS uuid), 'LEGACY_CUSTOM', 'Trụ đã chuyển đổi', 'dc', 1000, 1,
                'ccs2', 1000, CAST(:policy AS jsonb), 'migration', 1, 'retired')
        """).bindparams(id=LEGACY_CHARGER_TYPE_ID, policy='{"strategy":"legacy"}')
    )

    op.add_column("vehicles", sa.Column("vehicle_model_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("vehicles", sa.Column("color", sa.String(50)))
    op.add_column("vehicles", sa.Column("note", sa.Text()))
    op.add_column("vehicles", sa.Column("current_soc", sa.Numeric(5, 2)))
    op.execute(sa.text("UPDATE vehicles SET vehicle_model_id=CAST(:id AS uuid)").bindparams(id=LEGACY_VEHICLE_MODEL_ID))
    op.alter_column("vehicles", "vehicle_model_id", nullable=False)
    op.create_foreign_key("fk_vehicles_vehicle_model_id_vehicle_models", "vehicles", "vehicle_models", ["vehicle_model_id"], ["id"])
    op.create_index("ix_vehicles_vehicle_model_id", "vehicles", ["vehicle_model_id"])

    op.add_column("chargers", sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("chargers", sa.Column("charger_type_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.execute(
        sa.text(
            "UPDATE chargers SET station_id=CAST(:s AS uuid), "
            "charger_type_id=CAST(:t AS uuid)"
        ).bindparams(s=DEFAULT_STATION_ID, t=LEGACY_CHARGER_TYPE_ID)
    )
    op.alter_column("chargers", "station_id", nullable=False)
    op.alter_column("chargers", "charger_type_id", nullable=False)
    op.create_foreign_key("fk_chargers_station_id_charging_stations", "chargers", "charging_stations", ["station_id"], ["id"])
    op.create_foreign_key("fk_chargers_charger_type_id_charger_types", "chargers", "charger_types", ["charger_type_id"], ["id"])
    op.create_index("ix_chargers_station_id", "chargers", ["station_id"])

    op.create_table(
        "charger_connectors",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("charger_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("chargers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connector_number", sa.Integer(), nullable=False),
        sa.Column("connector_type", postgresql.ENUM(name="connector_type", create_type=False), nullable=False),
        sa.Column("max_power_kw", sa.Numeric(8, 2), nullable=False),
        sa.Column("current_power_kw", sa.Numeric(8, 2), nullable=False, server_default="0"),
        sa.Column("status", connector_status, nullable=False, server_default="available"),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("charger_id", "connector_number", name="uq_charger_connector_number"),
    )
    op.create_index("ix_charger_connectors_charger_id", "charger_connectors", ["charger_id"])
    op.create_index("ix_charger_connectors_status", "charger_connectors", ["status"])
    op.execute("""
        INSERT INTO charger_connectors
          (id, charger_id, connector_number, connector_type, max_power_kw,
           current_power_kw, status, last_seen_at)
        SELECT gen_random_uuid(), id, 1, connector_type, max_power_kw,
               current_power_kw,
               CASE WHEN status::text IN ('charging','reserved') THEN 'occupied'::connector_status
                    WHEN status::text IN ('faulted','offline','maintenance') THEN 'unavailable'::connector_status
                    ELSE 'available'::connector_status END,
               last_seen_at
        FROM chargers
    """)

    op.create_table(
        "pricing_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("charging_stations.id", ondelete="CASCADE")),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="VND"),
        sa.Column("energy_rate_vnd_per_kwh", sa.Numeric(14, 2), nullable=False),
        sa.Column("idle_fee_tiers", postgresql.JSONB(), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.execute(sa.text("""
        INSERT INTO pricing_policies
          (id, station_id, name, version, energy_rate_vnd_per_kwh,
           idle_fee_tiers, effective_from)
        VALUES (gen_random_uuid(), CAST(:station AS uuid), 'VinFast standard charging', 1, 3858,
          CAST(:tiers AS jsonb), now())
    """).bindparams(
        station=DEFAULT_STATION_ID,
        tiers='[{"from_minute":1,"to_minute":10,"rate_vnd_per_minute":0},'
        '{"from_minute":11,"to_minute":60,"rate_vnd_per_minute":1000},'
        '{"from_minute":61,"to_minute":120,"rate_vnd_per_minute":2000},'
        '{"from_minute":121,"to_minute":null,"rate_vnd_per_minute":4000}]',
    ))

    op.execute("ALTER TYPE charging_session_status ADD VALUE IF NOT EXISTS 'charge_finished'")
    op.execute("ALTER TYPE charging_session_status ADD VALUE IF NOT EXISTS 'unplugged'")
    session_columns = [
        sa.Column("connector_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("current_soc", sa.Numeric(5, 2)),
        sa.Column("target_soc", sa.Numeric(5, 2), nullable=True),
        sa.Column("charging_completed_at", sa.DateTime(timezone=True)),
        sa.Column("unplugged_at", sa.DateTime(timezone=True)),
        sa.Column("last_meter_value_kwh", sa.Numeric(12, 3)),
        sa.Column("last_meter_at", sa.DateTime(timezone=True)),
        sa.Column("soc_source", sa.String(20), nullable=False, server_default="estimated"),
        sa.Column("energy_fee", sa.Numeric(14, 0), nullable=False, server_default="0"),
        sa.Column("idle_fee", sa.Numeric(14, 0), nullable=False, server_default="0"),
        sa.Column("total_amount", sa.Numeric(14, 0)),
        sa.Column("currency", sa.String(3), nullable=False, server_default="VND"),
        sa.Column("pricing_snapshot", postgresql.JSONB(), nullable=True),
        sa.Column("plug_in_event_id", sa.String(100), nullable=True),
        sa.Column("unplug_event_id", sa.String(100)),
        sa.Column("session_source", sa.String(30), nullable=False, server_default="legacy"),
    ]
    for column in session_columns:
        op.add_column("charging_sessions", column)
    op.execute(sa.text("""
        UPDATE charging_sessions s SET
          connector_id=(SELECT c.id FROM charger_connectors c WHERE c.charger_id=s.charger_id LIMIT 1),
          station_id=CAST(:station AS uuid),
          current_soc=COALESCE(s.end_soc, s.start_soc),
          target_soc=COALESCE(s.end_soc, 100),
          pricing_snapshot=CAST(:snapshot AS jsonb),
          plug_in_event_id='legacy-' || s.id::text
    """).bindparams(
        station=DEFAULT_STATION_ID,
        snapshot='{"policy_version":1,"energy_rate_vnd_per_kwh":"3858",'
        '"currency":"VND","idle_fee_tiers":['
        '{"from_minute":1,"to_minute":10,"rate_vnd_per_minute":0},'
        '{"from_minute":11,"to_minute":60,"rate_vnd_per_minute":1000},'
        '{"from_minute":61,"to_minute":120,"rate_vnd_per_minute":2000},'
        '{"from_minute":121,"to_minute":null,"rate_vnd_per_minute":4000}]}',
    ))
    for name in ("connector_id", "station_id", "target_soc", "pricing_snapshot", "plug_in_event_id"):
        op.alter_column("charging_sessions", name, nullable=False)
    op.alter_column("charging_sessions", "request_id", nullable=True)
    op.create_foreign_key("fk_charging_sessions_connector_id_charger_connectors", "charging_sessions", "charger_connectors", ["connector_id"], ["id"])
    op.create_foreign_key("fk_charging_sessions_station_id_charging_stations", "charging_sessions", "charging_stations", ["station_id"], ["id"])
    op.create_unique_constraint("uq_charging_sessions_plug_in_event_id", "charging_sessions", ["plug_in_event_id"])
    op.create_unique_constraint("uq_charging_sessions_unplug_event_id", "charging_sessions", ["unplug_event_id"])
    op.create_index("ix_charging_sessions_connector_id", "charging_sessions", ["connector_id"])
    op.create_index("ix_charging_sessions_station_id", "charging_sessions", ["station_id"])

    op.add_column("charging_requests", sa.Column("origin_latitude", sa.Numeric(9, 6)))
    op.add_column("charging_requests", sa.Column("origin_longitude", sa.Numeric(9, 6)))
    op.add_column("charging_requests", sa.Column("location_accuracy_m", sa.Numeric(10, 2)))
    op.add_column("charging_requests", sa.Column("location_observed_at", sa.DateTime(timezone=True)))
    op.add_column("charging_requests", sa.Column("preferred_station_id", postgresql.UUID(as_uuid=True)))
    op.add_column(
        "charging_requests",
        sa.Column("max_search_radius_km", sa.Numeric(7, 2), nullable=False, server_default="20"),
    )
    op.create_foreign_key(
        "fk_charging_requests_preferred_station_id_charging_stations",
        "charging_requests", "charging_stations", ["preferred_station_id"], ["id"],
        ondelete="SET NULL",
    )

    op.add_column("charging_schedules", sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("charging_schedules", sa.Column("connector_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("charging_schedules", sa.Column("route_distance_km", sa.Numeric(9, 2)))
    op.add_column("charging_schedules", sa.Column("route_duration_minutes", sa.Numeric(9, 2)))
    op.add_column("charging_schedules", sa.Column("route_source", sa.String(30)))
    op.execute(sa.text("""
        UPDATE charging_schedules s SET
          station_id=CAST(:station AS uuid),
          connector_id=(SELECT c.id FROM charger_connectors c WHERE c.charger_id=s.charger_id LIMIT 1)
    """).bindparams(station=DEFAULT_STATION_ID))
    op.alter_column("charging_schedules", "station_id", nullable=False)
    op.alter_column("charging_schedules", "connector_id", nullable=False)
    op.create_foreign_key(
        "fk_charging_schedules_station_id_charging_stations",
        "charging_schedules", "charging_stations", ["station_id"], ["id"],
    )
    op.create_foreign_key(
        "fk_charging_schedules_connector_id_charger_connectors",
        "charging_schedules", "charger_connectors", ["connector_id"], ["id"],
    )
    op.create_index("ix_charging_schedules_station_id", "charging_schedules", ["station_id"])
    op.create_index("ix_charging_schedules_connector_id", "charging_schedules", ["connector_id"])

    for table in ("grid_configs", "grid_telemetry", "electricity_tariffs"):
        op.add_column(table, sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=True))
        op.execute(
            sa.text(f"UPDATE {table} SET station_id=CAST(:station AS uuid)").bindparams(
                station=DEFAULT_STATION_ID
            )
        )
        op.alter_column(table, "station_id", nullable=False)
        op.create_foreign_key(
            f"fk_{table}_station_id_charging_stations",
            table, "charging_stations", ["station_id"], ["id"], ondelete="CASCADE",
        )
        op.create_index(f"ix_{table}_station_id", table, ["station_id"])

    op.add_column("charger_telemetry", sa.Column("connector_id", postgresql.UUID(as_uuid=True)))
    op.execute("""
        UPDATE charger_telemetry t SET connector_id=(
          SELECT c.id FROM charger_connectors c WHERE c.charger_id=t.charger_id LIMIT 1
        )
    """)
    op.create_foreign_key(
        "fk_charger_telemetry_connector_id_charger_connectors",
        "charger_telemetry", "charger_connectors", ["connector_id"], ["id"], ondelete="CASCADE",
    )
    op.create_index("ix_charger_telemetry_connector_id", "charger_telemetry", ["connector_id"])


def downgrade() -> None:
    raise RuntimeError("This replacement migration is intentionally irreversible")

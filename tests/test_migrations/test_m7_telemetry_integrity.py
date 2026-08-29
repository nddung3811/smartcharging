from __future__ import annotations

import asyncio
import os
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from migrations.versions import f03600000009_add_telemetry_event_integrity as migration
from src.core.asyncio_compat import configure_windows_selector_event_loop
from src.core.connectors import ConnectorType
from src.core.database import AsyncSessionLocal
from src.db.models.catalog import ChargerType
from src.db.models.charger import Charger
from src.db.models.charger_telemetry import ChargerTelemetry, TelemetryProcessingStatus
from src.db.models.station import ChargingStation, StationStatus
from src.schemas.charger_telemetry import ChargerTelemetryCreate
from src.services.base import utc_now
from src.services.telemetry import TelemetryService

configure_windows_selector_event_loop()


def test_m7_migration_extends_the_single_m6_closeout_head() -> None:
    assert migration.down_revision == "f03600000008"
    assert migration.revision == "f03600000009"


def test_charger_telemetry_exposes_durable_event_identity_and_outcome() -> None:
    columns = set(ChargerTelemetry.__table__.columns.keys())
    assert {
        "occurred_at",
        "received_at",
        "source",
        "source_event_id",
        "processing_status",
        "processing_reason",
        "raw_payload",
    } <= columns
    constraints = {item.name for item in ChargerTelemetry.__table__.constraints}
    assert "uq_charger_telemetry_source_event" in constraints


def test_legacy_measured_at_input_is_normalized_to_occurred_at() -> None:
    occurred_at = utc_now()
    payload = ChargerTelemetryCreate.model_validate(
        {
            "charger_id": uuid.uuid4(),
            "measured_at": occurred_at,
            "source_event_id": "legacy-client-event",
        }
    )

    assert payload.occurred_at == occurred_at
    assert "measured_at" not in payload.model_dump()


@pytest.mark.asyncio
async def test_postgresql_concurrent_retry_creates_one_observation_and_transition() -> None:
    if os.getenv("P036_TEST_MIGRATED_DATABASE") != "1":
        pytest.skip("requires the isolated fresh PostgreSQL service from CI")
    fixture_key = uuid.uuid4().hex[:12]
    station_id = uuid.uuid4()
    charger_id = uuid.uuid4()
    async with AsyncSessionLocal() as setup_session:
        charger_type = await setup_session.scalar(select(ChargerType).order_by(ChargerType.id).limit(1))
        assert charger_type is not None
        setup_session.add(
            ChargingStation(
                id=station_id,
                code=f"M7-{fixture_key}",
                name="M7 concurrent telemetry fixture",
                latitude=Decimal("21"),
                longitude=Decimal("105.8"),
                status=StationStatus.ACTIVE,
                grid_power_limit_kw=Decimal("60"),
                reserved_power_kw=Decimal("0"),
            )
        )
        setup_session.add(
            Charger(
                id=charger_id,
                station_id=station_id,
                charger_type_id=charger_type.id,
                code=f"M7-{fixture_key}-CHARGER",
                name="M7 charger",
                connector_type=ConnectorType.CCS2,
                max_power_kw=Decimal("60"),
                current_power_kw=Decimal("0"),
            )
        )
        await setup_session.commit()
        occurred_at = utc_now() + timedelta(seconds=1)
    source_event_id = f"concurrent-{uuid.uuid4()}"
    payload = ChargerTelemetryCreate(
        charger_id=charger_id,
        occurred_at=occurred_at,
        source="m7-postgresql-test",
        source_event_id=source_event_id,
        power_kw=Decimal("0"),
        raw_payload={"test": "concurrent_retry"},
    )

    async def ingest() -> int:
        async with AsyncSessionLocal() as session:
            observation = await TelemetryService(session).ingest_charger(payload)
            return observation.id

    try:
        first_id, second_id = await asyncio.gather(ingest(), ingest())
        assert first_id == second_id
        async with AsyncSessionLocal() as verify_session:
            rows = list(
                (
                    await verify_session.scalars(
                        select(ChargerTelemetry).where(
                            ChargerTelemetry.source == payload.source,
                            ChargerTelemetry.source_event_id == source_event_id,
                        )
                    )
                ).all()
            )
            assert len(rows) == 1
            assert rows[0].processing_status == TelemetryProcessingStatus.APPLIED.value
    finally:
        async with AsyncSessionLocal() as cleanup_session:
            await cleanup_session.execute(
                delete(ChargerTelemetry).where(
                    ChargerTelemetry.source == payload.source,
                    ChargerTelemetry.source_event_id == source_event_id,
                )
            )
            await cleanup_session.execute(delete(Charger).where(Charger.id == charger_id))
            await cleanup_session.execute(
                delete(ChargingStation).where(ChargingStation.id == station_id)
            )
            await cleanup_session.commit()

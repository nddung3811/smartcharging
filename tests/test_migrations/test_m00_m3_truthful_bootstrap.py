from __future__ import annotations

import os

import pytest
from sqlalchemy import func, select

from migrations.versions import f03600000005_deactivate_connectorless_legacy_site as migration
from src.core.database import AsyncSessionLocal
from src.db.models.charger import Charger, ChargerConnector
from src.db.models.station import ChargingStation, StationStatus
from src.schemas.health import ReadinessReason
from src.services.readiness import inspect_business_readiness

# The m00 prefix makes this module collect before stateful migration integration tests. Those
# tests intentionally commit provisioned stations into the shared CI database.


def test_corrective_migration_only_deactivates_connectorless_legacy_site(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    statements: list[str] = []
    monkeypatch.setattr(migration.op, "execute", lambda statement: statements.append(str(statement)))

    migration.upgrade()
    migration.upgrade()
    migration.downgrade()

    assert len(statements) == 2
    assert statements[0] == statements[1]
    sql = " ".join(statements[0].split())
    assert "UPDATE charging_stations AS station" in sql
    assert "station.code = 'LEGACY-SITE'" in sql
    assert "station.status IN ('active', 'busy')" in sql
    assert "NOT EXISTS" in sql
    assert "JOIN charger_connectors" in sql
    assert "SET status = 'inactive'" in sql
    assert "INSERT" not in sql
    assert "DELETE" not in sql


@pytest.mark.asyncio
async def test_ci_fresh_migrated_schema_is_truthfully_not_ready() -> None:
    if os.getenv("P036_TEST_MIGRATED_DATABASE") != "1":
        pytest.skip("requires the isolated fresh PostgreSQL service from CI")

    async with AsyncSessionLocal() as db:
        legacy = await db.scalar(select(ChargingStation).where(ChargingStation.code == "LEGACY-SITE"))
        assert legacy is not None
        connector_count = int(
            await db.scalar(
                select(func.count(ChargerConnector.id))
                .join(Charger, Charger.id == ChargerConnector.charger_id)
                .where(Charger.station_id == legacy.id)
            )
            or 0
        )
        if connector_count == 0:
            assert legacy.status is StationStatus.INACTIVE
        readiness = await inspect_business_readiness(db)
        assert readiness.reason_code is ReadinessReason.NO_OPERATIONAL_STATION

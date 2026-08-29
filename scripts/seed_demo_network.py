"""Explicitly provision the small deterministic demo charging network."""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.db.models.catalog import CatalogStatus, ChargerType
from src.db.models.charger import Charger
from src.db.models.station import ChargingStation, StationStatus
from src.schemas.station import ChargerMixItem, StationProvisionCreate
from src.services.station import StationService

DEMO_SEED_KEY = "p036-demo-network-v1"
DEMO_STATION_CODE = "DEMO-SITE"
DEMO_CHARGER_TYPE_CODE = "VF_DC_60_2"


class DemoSeedBlockedError(RuntimeError):
    pass


def _station_report(
    station: ChargingStation,
    *,
    created: bool,
    environment: str,
) -> dict[str, Any]:
    return {
        "seed": DEMO_SEED_KEY,
        "environment": environment,
        "created": int(created),
        "unchanged": int(not created),
        "station_code": station.code,
        "station_status": station.status.value,
        "charger_template": DEMO_CHARGER_TYPE_CODE,
        "connector_count": sum(len(charger.connectors) for charger in station.chargers),
        "provenance": "P036_SIMULATED",
    }


async def seed_demo_network(
    db: AsyncSession,
    *,
    environment: str | None = None,
) -> dict[str, Any]:
    runtime_environment = environment or settings.app_env
    if settings.app_env == "production" or runtime_environment == "production":
        raise DemoSeedBlockedError("Demo network seed is disabled in production")

    existing = await db.scalar(
        select(ChargingStation)
        .where(ChargingStation.provisioning_key == DEMO_SEED_KEY)
        .options(selectinload(ChargingStation.chargers).selectinload(Charger.connectors))
    )
    if existing is not None:
        return _station_report(
            existing,
            created=False,
            environment=runtime_environment,
        )

    charger_type = await db.scalar(
        select(ChargerType).where(
            ChargerType.code == DEMO_CHARGER_TYPE_CODE,
            ChargerType.specification_version == 1,
            ChargerType.status == CatalogStatus.PUBLISHED,
        )
    )
    if charger_type is None:
        raise RuntimeError(f"Published charger template {DEMO_CHARGER_TYPE_CODE} version 1 is required")

    station = await StationService(db).provision(
        StationProvisionCreate(
            code=DEMO_STATION_CODE,
            name="P-036 deterministic demo station",
            address="Hanoi demo network",
            latitude=Decimal("21.028511"),
            longitude=Decimal("105.804817"),
            status=StationStatus.ACTIVE,
            grid_power_limit_kw=Decimal("120"),
            reserved_power_kw=Decimal("0"),
            charger_mix=[ChargerMixItem(charger_type_id=charger_type.id, quantity=1)],
            idempotency_key=DEMO_SEED_KEY,
        )
    )
    station.metadata_json = {
        "provenance": "P036_SIMULATED",
        "seed": DEMO_SEED_KEY,
    }
    await db.commit()
    return _station_report(
        station,
        created=True,
        environment=runtime_environment,
    )


async def _run() -> dict[str, Any]:
    async with AsyncSessionLocal() as db:
        return await seed_demo_network(db)


def main() -> int:
    try:
        report = asyncio.run(_run())
    except DemoSeedBlockedError as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

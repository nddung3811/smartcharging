"""Idempotently import developer1 reference catalogs into final's PostgreSQL."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, select

from src.core.connectors import normalize_connector
from src.core.database import AsyncSessionLocal
from src.db.models.catalog import CatalogStatus, VehicleModel
from src.db.models.electricity_tariff import ElectricityTariff
from src.db.models.station import ChargingStation

REFERENCE_ROOT = Path(__file__).resolve().parents[1] / "data" / "reference"
IMPORT_PREFIX = "P036 reference:"


def _load(name: str) -> dict:
    return json.loads((REFERENCE_ROOT / name).read_text(encoding="utf-8"))


def _clock(minute: int) -> time:
    if minute == 1440:
        return time(23, 59, 59, 999999)
    return time(minute // 60, minute % 60)


async def import_reference_data(*, dry_run: bool = False) -> dict[str, int]:
    vehicles = _load("vehicle_catalog.json")
    tariffs = _load("operator_tariff_profiles.json")
    assignments = _load("station_tariff_assignments.json")
    counts = {"vehicle_models": 0, "tariff_windows": 0, "stations": 0}
    profiles = {item["profile_id"]: item for item in tariffs["profiles"]}
    effective = datetime.fromisoformat(tariffs["effective_from"]).replace(tzinfo=UTC)

    async with AsyncSessionLocal() as session:
        for item in vehicles["vehicles"]:
            model = await session.scalar(
                select(VehicleModel).where(
                    VehicleModel.code == item["vehicle_id"],
                    VehicleModel.specification_version == 1,
                )
            )
            values = {
                "manufacturer": item["manufacturer"],
                "display_name": item["model"],
                "variant": item.get("variant"),
                "battery_capacity_kwh": Decimal(str(item["battery_usable_kwh"])),
                "max_ac_power_kw": Decimal(str(item["max_ac_charge_kw"])),
                "max_dc_power_kw": Decimal(str(item["max_dc_charge_kw"])),
                "connector_types": [
                    normalize_connector(item["connector_dc"], field_name="connector_dc").value,
                    normalize_connector(item["connector_ac"], field_name="connector_ac").value,
                ],
                "source": f"{IMPORT_PREFIX} {vehicles['dataset_version']}",
                "status": CatalogStatus.PUBLISHED,
                "metadata_json": {
                    "provenance": item["provenance"],
                    "field_provenance": item["field_provenance"],
                    "source_reference": item.get("source_reference"),
                },
            }
            if model is None:
                session.add(VehicleModel(code=item["vehicle_id"], specification_version=1, **values))
            else:
                for key, value in values.items():
                    setattr(model, key, value)
            counts["vehicle_models"] += 1

        stations = list((await session.scalars(select(ChargingStation))).all())
        await session.execute(
            delete(ElectricityTariff).where(ElectricityTariff.name.like(f"{IMPORT_PREFIX}%"))
        )
        for station in stations:
            profile_id = assignments["station_overrides"].get(
                station.code, assignments["default_tariff_profile_id"]
            )
            profile = profiles[profile_id]
            for weekday in range(7):
                for index, period in enumerate(profile["periods"], start=1):
                    session.add(
                        ElectricityTariff(
                            station_id=station.id,
                            # The legacy uniqueness contract does not include
                            # station_id, so station identity belongs in name.
                            name=f"{IMPORT_PREFIX}{station.code}:{profile_id}:{index}",
                            day_of_week=weekday,
                            start_time=_clock(period["start_minute"]),
                            end_time=_clock(period["end_minute"]),
                            price_per_kwh=Decimal(str(period["procurement_cost_per_kwh"])),
                            tariff_type=period["period"].lower(),
                            effective_from=effective,
                            is_active=True,
                        )
                    )
                    counts["tariff_windows"] += 1
            counts["stations"] += 1
        if dry_run:
            await session.rollback()
        else:
            await session.commit()
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    counts = asyncio.run(import_reference_data(dry_run=args.dry_run))
    print(json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

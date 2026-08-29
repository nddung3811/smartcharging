"""Idempotently import developer1 reference catalogs into final's PostgreSQL."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select

from src.core.connectors import normalize_connector
from src.core.database import AsyncSessionLocal
from src.db.models.catalog import CatalogStatus, VehicleModel
from src.db.models.electricity_tariff import ElectricityTariff
from src.db.models.station import ChargingStation

REFERENCE_ROOT = Path(__file__).resolve().parents[1] / "data" / "reference"
IMPORT_PREFIX = "P036 reference:"
CATALOG_AUTHORITY = "data/reference/vehicle_catalog.json"

# Reference IDs are import aliases. Existing migration/main codes remain the
# canonical runtime identity so Vehicle foreign keys never need to be replaced.
CANONICAL_VEHICLE_CODES: dict[str, str] = {
    "vinfast-vf3-standard": "VF3",
    "vinfast-vf5-plus": "VF5",
    "vinfast-vf6-eco": "VF6",
    "vinfast-vf6-plus": "VF6",
    "vinfast-vf7-eco": "VF7_ECO",
    "vinfast-vf7-plus": "VF7_PLUS",
    "vinfast-vf8-eco": "VF8_ECO",
    "vinfast-vf8-plus": "VF8_PLUS",
    "vinfast-vf9-eco": "VF9_ECO",
    "vinfast-vf9-plus": "VF9_PLUS",
}
TECHNICAL_PROVENANCE_FIELDS = (
    "battery_usable_kwh",
    "max_dc_charge_kw",
    "max_ac_charge_kw",
    "connector_dc",
    "connector_ac",
)
REFERENCE_FILES = (
    "operator_tariff_profiles.json",
    "station_tariff_assignments.json",
    "vehicle_catalog.json",
)


@dataclass(frozen=True)
class ValidatedVehicleReference:
    item: dict[str, Any]
    canonical_code: str
    technical: dict[str, Any]
    has_publish_authority: bool


def _load(name: str) -> dict:
    return json.loads((REFERENCE_ROOT / name).read_text(encoding="utf-8"))


def _dataset_checksum() -> str:
    digest = hashlib.sha256()
    for name in REFERENCE_FILES:
        digest.update(name.encode())
        digest.update(b"\0")
        digest.update((REFERENCE_ROOT / name).read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _clock(minute: int) -> time:
    if minute == 1440:
        return time(23, 59, 59, 999999)
    return time(minute // 60, minute % 60)


def canonical_vehicle_code(item: dict[str, Any]) -> str:
    try:
        return CANONICAL_VEHICLE_CODES[item["vehicle_id"]]
    except KeyError as exc:
        raise ValueError(f"Unknown reference vehicle identity: {item.get('vehicle_id')}") from exc


def normalize_station_code(value: str) -> str:
    return " ".join(value.strip().upper().split())


def _has_publish_authority(item: dict[str, Any]) -> bool:
    field_provenance = item.get("field_provenance") or {}
    return (
        item.get("provenance") == "PUBLIC_SOURCE"
        and bool(item.get("source_reference"))
        and all(field_provenance.get(field) == "PUBLIC_SOURCE" for field in TECHNICAL_PROVENANCE_FIELDS)
    )


def _positive_decimal(item: dict[str, Any], field: str, unit: str) -> Decimal:
    try:
        value = Decimal(str(item[field]))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{item.get('vehicle_id')}.{field} must be a numeric {unit} value") from exc
    if not value.is_finite() or value <= 0:
        raise ValueError(f"{item.get('vehicle_id')}.{field} must be positive {unit}")
    return value


def _technical_values(item: dict[str, Any]) -> dict[str, Any]:
    connectors = [
        normalize_connector(item.get("connector_dc"), field_name="connector_dc").value,
        normalize_connector(item.get("connector_ac"), field_name="connector_ac").value,
    ]
    if len(connectors) != len(set(connectors)):
        raise ValueError(f"{item.get('vehicle_id')} has duplicate connector capabilities")
    return {
        "battery_capacity_kwh": _positive_decimal(item, "battery_usable_kwh", "kWh"),
        "max_ac_power_kw": _positive_decimal(item, "max_ac_charge_kw", "kW"),
        "max_dc_power_kw": _positive_decimal(item, "max_dc_charge_kw", "kW"),
        "connector_types": connectors,
    }


def _validated_vehicle_references(catalog: dict[str, Any]) -> list[ValidatedVehicleReference]:
    rows: list[ValidatedVehicleReference] = []
    reference_ids: set[str] = set()
    for item in catalog.get("vehicles", []):
        reference_id = item.get("vehicle_id")
        if not isinstance(reference_id, str) or not reference_id:
            raise ValueError("Every vehicle reference must have a non-empty vehicle_id")
        if reference_id in reference_ids:
            raise ValueError(f"Duplicate reference vehicle identity: {reference_id}")
        reference_ids.add(reference_id)
        rows.append(
            ValidatedVehicleReference(
                item=item,
                canonical_code=canonical_vehicle_code(item),
                technical=_technical_values(item),
                has_publish_authority=_has_publish_authority(item),
            )
        )
    if not rows:
        raise ValueError("vehicle_catalog.json must contain at least one vehicle")
    return rows


def _technical_differences(
    model: VehicleModel,
    values: dict[str, Any],
) -> list[str]:
    differences: list[str] = []
    for field, expected in values.items():
        actual = getattr(model, field)
        if field == "connector_types":
            actual = [normalize_connector(value).value for value in actual]
        if actual != expected:
            differences.append(field)
    return differences


def _model_values(
    item: dict[str, Any],
    dataset_version: str,
    technical: dict[str, Any],
    current: VehicleModel | None,
) -> dict[str, Any]:
    return {
        "manufacturer": current.manufacturer if current else item["manufacturer"],
        "display_name": current.display_name if current else item["model"],
        "variant": current.variant if current else item.get("variant"),
        **technical,
        "charging_efficiency": (current.charging_efficiency if current else Decimal("0.9")),
        "energy_consumption_kwh_per_100_km": (current.energy_consumption_kwh_per_100_km if current else Decimal("20")),
        "source": f"{IMPORT_PREFIX} {dataset_version}",
        "status": CatalogStatus.PUBLISHED,
        "metadata_json": {
            "catalog_authority": CATALOG_AUTHORITY,
            "reference_vehicle_id": item["vehicle_id"],
            "provenance": item["provenance"],
            "field_provenance": item["field_provenance"],
            "source_reference": item.get("source_reference"),
        },
    }


def _record(
    report: dict[str, Any],
    outcome: str,
    *,
    reference_id: str,
    canonical_code: str,
    reason: str,
    version: int | None = None,
    differences: list[str] | None = None,
    provenance: str,
    has_publish_authority: bool,
) -> None:
    report[outcome] += 1
    report["items"].append(
        {
            "reference_id": reference_id,
            "canonical_code": canonical_code,
            "outcome": outcome,
            "reason": reason,
            "version": version,
            "differences": differences or [],
            "provenance": provenance,
            "has_publish_authority": has_publish_authority,
        }
    )


async def import_reference_data(*, dry_run: bool = False) -> dict[str, Any]:
    vehicles = _load("vehicle_catalog.json")
    tariffs = _load("operator_tariff_profiles.json")
    assignments = _load("station_tariff_assignments.json")
    validated_vehicles = _validated_vehicle_references(vehicles)
    report: dict[str, Any] = {
        "dataset_version": vehicles["dataset_version"],
        "dataset_checksum": _dataset_checksum(),
        "dry_run": dry_run,
        "created": 0,
        "unchanged": 0,
        "versioned": 0,
        "conflict": 0,
        "skipped": 0,
        "retired_aliases": 0,
        "tariff_windows": 0,
        "stations": 0,
        "items": [],
    }
    profiles = {item["profile_id"]: item for item in tariffs["profiles"]}
    default_profile_id = assignments["default_tariff_profile_id"]
    if default_profile_id not in profiles:
        raise ValueError(f"Unknown default tariff profile: {default_profile_id}")
    normalized_overrides: dict[str, str] = {}
    for station_code, profile_id in assignments["station_overrides"].items():
        normalized_code = normalize_station_code(station_code)
        if profile_id not in profiles:
            raise ValueError(f"Unknown tariff profile for {station_code}: {profile_id}")
        previous = normalized_overrides.get(normalized_code)
        if previous is not None and previous != profile_id:
            raise ValueError(f"Conflicting tariff overrides for station code: {normalized_code}")
        normalized_overrides[normalized_code] = profile_id
    effective = datetime.fromisoformat(tariffs["effective_from"]).replace(tzinfo=UTC)

    async with AsyncSessionLocal() as session:
        for reference in validated_vehicles:
            item = reference.item
            canonical_code = reference.canonical_code
            reference_id = item["vehicle_id"]
            model = await session.scalar(
                select(VehicleModel)
                .where(VehicleModel.code == canonical_code)
                .order_by(VehicleModel.specification_version.desc())
            )
            legacy_alias = (
                await session.scalar(
                    select(VehicleModel)
                    .where(VehicleModel.code == reference_id)
                    .order_by(VehicleModel.specification_version.desc())
                )
                if reference_id != canonical_code
                else None
            )
            if model is None and legacy_alias is not None:
                legacy_alias.code = canonical_code
                model = legacy_alias
            elif (
                model is not None
                and legacy_alias is not None
                and legacy_alias.id != model.id
                and legacy_alias.status != CatalogStatus.RETIRED
            ):
                legacy_alias.status = CatalogStatus.RETIRED
                report["retired_aliases"] += 1

            technical = reference.technical
            authority = reference.has_publish_authority
            if model is None:
                if not authority:
                    _record(
                        report,
                        "skipped",
                        reference_id=reference_id,
                        canonical_code=canonical_code,
                        reason="insufficient_authority_for_new_model",
                        provenance=item["provenance"],
                        has_publish_authority=authority,
                    )
                    continue
                values = _model_values(
                    item,
                    vehicles["dataset_version"],
                    technical,
                    None,
                )
                session.add(
                    VehicleModel(
                        code=canonical_code,
                        specification_version=1,
                        **values,
                    )
                )
                _record(
                    report,
                    "created",
                    reference_id=reference_id,
                    canonical_code=canonical_code,
                    reason="authoritative_reference_created",
                    version=1,
                    provenance=item["provenance"],
                    has_publish_authority=authority,
                )
            else:
                differences = _technical_differences(model, technical)
                if not differences and model.status == CatalogStatus.PUBLISHED:
                    _record(
                        report,
                        "unchanged",
                        reference_id=reference_id,
                        canonical_code=canonical_code,
                        reason="same_technical_specification",
                        version=model.specification_version,
                        provenance=item["provenance"],
                        has_publish_authority=authority,
                    )
                    continue
                if not authority:
                    _record(
                        report,
                        "conflict",
                        reference_id=reference_id,
                        canonical_code=canonical_code,
                        reason="technical_conflict_without_publish_authority",
                        version=model.specification_version,
                        differences=differences,
                        provenance=item["provenance"],
                        has_publish_authority=authority,
                    )
                    continue
                maximum_version = await session.scalar(
                    select(func.max(VehicleModel.specification_version)).where(VehicleModel.code == canonical_code)
                )
                next_version = int(maximum_version or model.specification_version) + 1
                model.status = CatalogStatus.RETIRED
                values = _model_values(
                    item,
                    vehicles["dataset_version"],
                    technical,
                    model,
                )
                session.add(
                    VehicleModel(
                        code=canonical_code,
                        specification_version=next_version,
                        **values,
                    )
                )
                _record(
                    report,
                    "versioned",
                    reference_id=reference_id,
                    canonical_code=canonical_code,
                    reason="authoritative_technical_change",
                    version=next_version,
                    differences=differences,
                    provenance=item["provenance"],
                    has_publish_authority=authority,
                )

        stations = list((await session.scalars(select(ChargingStation))).all())
        await session.execute(delete(ElectricityTariff).where(ElectricityTariff.name.like(f"{IMPORT_PREFIX}%")))
        for station in stations:
            profile_id = normalized_overrides.get(
                normalize_station_code(station.code),
                default_profile_id,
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
                    report["tariff_windows"] += 1
            report["stations"] += 1
        if dry_run:
            await session.rollback()
        else:
            await session.commit()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    report = asyncio.run(import_reference_data(dry_run=args.dry_run))
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

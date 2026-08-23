"""Immutable JSON-backed EV vehicle catalog and SOC input derivation."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from src.data_pipeline.reference_data import ReferenceProvenance
from src.domain.charging import ConnectorType

DEFAULT_VEHICLE_CATALOG_PATH = Path(__file__).parents[2] / "data" / "reference" / "vehicle_catalog.json"


@dataclass(frozen=True, slots=True)
class VehicleRecord:
    vehicle_id: str
    manufacturer: str
    model: str
    variant: str
    model_year: int | None
    market: str
    battery_usable_kwh: float
    battery_gross_kwh: float | None
    max_dc_charge_kw: float
    max_ac_charge_kw: float | None
    connector_dc: ConnectorType
    connector_ac: str | None
    provenance: ReferenceProvenance
    field_provenance: Mapping[str, ReferenceProvenance]
    source_reference: str | None
    source_url: str | None
    notes: str | None

    def to_public_dict(self) -> dict[str, object]:
        return {
            "vehicle_id": self.vehicle_id,
            "manufacturer": self.manufacturer,
            "model": self.model,
            "variant": self.variant,
            "model_year": self.model_year,
            "market": self.market,
            "battery_usable_kwh": self.battery_usable_kwh,
            "battery_gross_kwh": self.battery_gross_kwh,
            "max_dc_charge_kw": self.max_dc_charge_kw,
            "max_ac_charge_kw": self.max_ac_charge_kw,
            "connector_dc": self.connector_dc.value,
            "connector_ac": self.connector_ac,
        }


@dataclass(frozen=True, slots=True)
class DerivedVehicleRequest:
    vehicle_id: str
    required_energy_kwh: float
    max_charge_power_kw: float
    connector_type: ConnectorType
    charging_mode: str
    dataset_version: str

    def to_dict(self) -> dict[str, object]:
        return {
            "vehicle_id": self.vehicle_id,
            "required_energy_kwh": self.required_energy_kwh,
            "max_charge_power_kw": self.max_charge_power_kw,
            "connector_type": self.connector_type.value,
            "charging_mode": self.charging_mode,
            "dataset_version": self.dataset_version,
        }


class VehicleCatalog:
    """Load and validate one catalog once, then serve immutable indexed records."""

    def __init__(self, path: Path = DEFAULT_VEHICLE_CATALOG_PATH) -> None:
        payload = _read_strict_json(path)
        if payload.get("schema_version") != "1.0":
            raise ValueError("vehicle catalog schema_version must be 1.0")
        self.schema_version = "1.0"
        self.dataset_version = _non_empty(payload.get("dataset_version"), "dataset_version")
        self.effective_from = _non_empty(payload.get("effective_from"), "effective_from")
        self.market = _non_empty(payload.get("market"), "market")
        self.provenance = _provenance(payload.get("provenance"), "dataset provenance")
        records_raw = payload.get("vehicles")
        if not isinstance(records_raw, list) or not records_raw:
            raise ValueError("vehicle catalog vehicles must be a non-empty list")
        records = tuple(sorted((_parse_vehicle(item) for item in records_raw), key=lambda item: item.vehicle_id))
        ids = [item.vehicle_id for item in records]
        if len(ids) != len(set(ids)):
            raise ValueError("vehicle catalog vehicle_id values must be unique")
        self._records = records
        self._by_id: Mapping[str, VehicleRecord] = MappingProxyType({item.vehicle_id: item for item in records})

    def list(self) -> tuple[VehicleRecord, ...]:
        return self._records

    def get(self, vehicle_id: str) -> VehicleRecord:
        try:
            return self._by_id[vehicle_id]
        except KeyError as error:
            raise KeyError(f"unknown vehicle_id: {vehicle_id}") from error

    def derive_request(
        self,
        vehicle_id: str,
        current_soc_percent: float,
        target_soc_percent: float,
        charging_mode: str = "DC",
    ) -> DerivedVehicleRequest:
        current = _finite_number(current_soc_percent, "current_soc_percent", positive=False)
        target = _finite_number(target_soc_percent, "target_soc_percent", positive=False)
        if not 0 <= current < target <= 100:
            raise ValueError("SOC must satisfy 0 <= current_soc_percent < target_soc_percent <= 100")
        if charging_mode != "DC":
            raise ValueError("canonical Product connector semantics currently support DC derivation only")
        vehicle = self.get(vehicle_id)
        energy = vehicle.battery_usable_kwh * (target - current) / 100
        return DerivedVehicleRequest(
            vehicle.vehicle_id,
            energy,
            vehicle.max_dc_charge_kw,
            vehicle.connector_dc,
            charging_mode,
            self.dataset_version,
        )


def _parse_vehicle(raw: object) -> VehicleRecord:
    if not isinstance(raw, dict):
        raise ValueError("vehicle record must be an object")
    provenance = _provenance(raw.get("provenance"), "vehicle provenance")
    field_raw = raw.get("field_provenance")
    if not isinstance(field_raw, dict):
        raise ValueError("vehicle field_provenance must be an object")
    field_provenance = MappingProxyType(
        {str(field): _provenance(value, f"field provenance {field}") for field, value in field_raw.items()}
    )
    required_traced = {"battery_usable_kwh", "max_dc_charge_kw", "connector_dc"}
    if not required_traced.issubset(field_provenance):
        raise ValueError("vehicle required derived fields must have field provenance")
    if provenance is ReferenceProvenance.PUBLIC_SOURCE and any(
        value is not ReferenceProvenance.PUBLIC_SOURCE for value in field_provenance.values()
    ):
        raise ValueError("PUBLIC_SOURCE vehicle record must not mask simulated or unknown field provenance")
    battery = _finite_number(raw.get("battery_usable_kwh"), "battery_usable_kwh")
    gross = _optional_finite_number(raw.get("battery_gross_kwh"), "battery_gross_kwh")
    dc_power = _finite_number(raw.get("max_dc_charge_kw"), "max_dc_charge_kw")
    ac_power = _optional_finite_number(raw.get("max_ac_charge_kw"), "max_ac_charge_kw")
    try:
        connector_dc = ConnectorType(_non_empty(raw.get("connector_dc"), "connector_dc"))
    except ValueError as error:
        raise ValueError("vehicle connector_dc is not supported by Product connector semantics") from error
    connector_ac = raw.get("connector_ac")
    if connector_ac is not None and connector_ac != "TYPE2":
        raise ValueError("vehicle connector_ac must be TYPE2 or null")
    return VehicleRecord(
        _non_empty(raw.get("vehicle_id"), "vehicle_id"),
        _non_empty(raw.get("manufacturer"), "manufacturer"),
        _non_empty(raw.get("model"), "model"),
        _non_empty(raw.get("variant"), "variant"),
        _optional_int(raw.get("model_year"), "model_year"),
        _non_empty(raw.get("market"), "market"),
        battery,
        gross,
        dc_power,
        ac_power,
        connector_dc,
        connector_ac,
        provenance,
        field_provenance,
        _optional_text(raw.get("source_reference")),
        _optional_text(raw.get("source_url")),
        _optional_text(raw.get("notes")),
    )


def _read_strict_json(path: Path) -> dict[str, object]:
    def reject_constant(value: str) -> None:
        raise ValueError(f"non-finite JSON number is invalid: {value}")

    try:
        payload = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot load vehicle catalog: {path}") from error
    if not isinstance(payload, dict):
        raise ValueError("vehicle catalog root must be an object")
    return payload


def _finite_number(value: object, field: str, *, positive: bool = True) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a finite number")
    try:
        result = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be a finite number") from error
    if not math.isfinite(result) or (positive and result <= 0):
        qualifier = "positive finite" if positive else "finite"
        raise ValueError(f"{field} must be {qualifier}")
    return result


def _optional_finite_number(value: object, field: str) -> float | None:
    return None if value is None else _finite_number(value, field)


def _optional_int(value: object, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be an integer or null")
    return value


def _non_empty(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("optional text must be null or a non-empty string")
    return value


def _provenance(value: object, field: str) -> ReferenceProvenance:
    try:
        return ReferenceProvenance(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} is invalid") from error

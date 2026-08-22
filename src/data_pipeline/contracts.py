"""Canonical Phase 1 data records and provenance contracts.

These records are deliberately separate from the runtime/domain objects. The
mapping boundary is explicit so external source schemas do not leak into M1-M5.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType


class ProvenanceType(StrEnum):
    REAL = "REAL"
    DERIVED = "DERIVED"
    CALIBRATED_SYNTHETIC = "CALIBRATED_SYNTHETIC"
    PURE_SYNTHETIC = "PURE_SYNTHETIC"


class CanonicalConnectorType(StrEnum):
    TYPE2_AC = "TYPE2_AC"
    CCS2_DC = "CCS2_DC"
    CHADEMO = "CHADEMO"


@dataclass(frozen=True, slots=True)
class ProvenanceRecord:
    provenance_type: ProvenanceType
    source_type: str
    source_name: str
    dataset_snapshot_id: str
    source_version: str | None = None
    source_sha256: str | None = None
    transformation: str | None = None
    transformation_version: str | None = None
    synthetic_flag: bool = False
    synthetic_reason: str | None = None
    seed: int | None = None
    generator_version: str | None = None
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for value, field_name in (
            (self.source_type, "source_type"),
            (self.source_name, "source_name"),
            (self.dataset_snapshot_id, "dataset_snapshot_id"),
        ):
            if not value:
                raise ValueError(f"{field_name} must not be empty")
        synthetic = self.provenance_type in {
            ProvenanceType.CALIBRATED_SYNTHETIC,
            ProvenanceType.PURE_SYNTHETIC,
        }
        if synthetic != self.synthetic_flag:
            raise ValueError("synthetic_flag must match provenance_type")
        if synthetic and not self.synthetic_reason:
            raise ValueError("synthetic provenance requires synthetic_reason")
        if not synthetic and self.synthetic_reason is not None:
            raise ValueError("real/derived provenance must not have synthetic_reason")
        if self.seed is not None and self.seed < 0:
            raise ValueError("provenance seed must not be negative")


@dataclass(frozen=True, slots=True)
class CanonicalVehicle:
    vehicle_model: str
    variant: str
    battery_capacity_published_kwh: float | None
    usable_battery_capacity_kwh: float | None
    max_ac_charge_power_kw: float | None
    max_dc_charge_power_kw: float | None
    connector_types: tuple[CanonicalConnectorType, ...]
    provenance: ProvenanceRecord

    def __post_init__(self) -> None:
        if not self.vehicle_model or not self.variant:
            raise ValueError("vehicle model and variant must not be empty")
        for value, field_name in (
            (self.battery_capacity_published_kwh, "published battery capacity"),
            (self.usable_battery_capacity_kwh, "usable battery capacity"),
            (self.max_ac_charge_power_kw, "maximum AC power"),
            (self.max_dc_charge_power_kw, "maximum DC power"),
        ):
            if value is not None and value <= 0:
                raise ValueError(f"{field_name} must be positive when known")
        if not self.connector_types:
            raise ValueError("vehicle must have at least one connector type")
        if self.usable_battery_capacity_kwh is not None and self.battery_capacity_published_kwh is not None:
            if self.usable_battery_capacity_kwh > self.battery_capacity_published_kwh:
                raise ValueError("usable capacity must not exceed published capacity")

    def max_power_for(self, connector_type: CanonicalConnectorType) -> float | None:
        if connector_type is CanonicalConnectorType.TYPE2_AC:
            return self.max_ac_charge_power_kw
        if connector_type is CanonicalConnectorType.CCS2_DC:
            return self.max_dc_charge_power_kw
        return self.max_dc_charge_power_kw


@dataclass(frozen=True, slots=True)
class CanonicalCharger:
    charger_catalog_id: str
    rated_power_kw: float
    connector_type: CanonicalConnectorType
    provenance: ProvenanceRecord

    def __post_init__(self) -> None:
        if not self.charger_catalog_id:
            raise ValueError("charger catalog id must not be empty")
        if self.rated_power_kw <= 0:
            raise ValueError("charger rated power must be positive")


@dataclass(frozen=True, slots=True)
class CanonicalChargingSession:
    """Normalized ACN session preserving source timestamp semantics."""

    session_id: str
    site_id: str | None
    station_id: str | None
    connection_time: datetime
    disconnect_time: datetime | None
    done_charging_time: datetime | None
    kwh_requested: float | None
    kwh_delivered: float | None
    requested_departure: datetime | None
    minutes_available: float | None
    provenance: ProvenanceRecord
    quality_flags: tuple[str, ...] = ()
    original_timestamps: Mapping[str, str | None] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.session_id:
            raise ValueError("session id must not be empty")
        for timestamp, field_name in (
            (self.connection_time, "connection_time"),
            (self.disconnect_time, "disconnect_time"),
            (self.done_charging_time, "done_charging_time"),
            (self.requested_departure, "requested_departure"),
        ):
            if timestamp is not None and timestamp.tzinfo is None:
                raise ValueError(f"{field_name} must be timezone-aware")
        for value, field_name in (
            (self.kwh_requested, "kwh_requested"),
            (self.kwh_delivered, "kwh_delivered"),
            (self.minutes_available, "minutes_available"),
        ):
            if value is not None and value < 0:
                raise ValueError(f"{field_name} must not be negative")
        object.__setattr__(self, "original_timestamps", MappingProxyType(dict(self.original_timestamps)))

    @property
    def has_valid_time_order(self) -> bool:
        if self.disconnect_time is not None and self.disconnect_time < self.connection_time:
            return False
        if self.done_charging_time is not None and self.done_charging_time < self.connection_time:
            return False
        if (
            self.done_charging_time is not None
            and self.disconnect_time is not None
            and self.done_charging_time > self.disconnect_time
        ):
            return False
        if self.requested_departure is not None and self.requested_departure < self.connection_time:
            return False
        return True

    @property
    def physical_dwell_minutes(self) -> float | None:
        if self.disconnect_time is None or not self.has_valid_time_order:
            return None
        return (self.disconnect_time - self.connection_time).total_seconds() / 60.0


@dataclass(frozen=True, slots=True)
class ScenarioManifest:
    profile_id: str
    scenario_name: str
    seed: int
    generator_version: str
    dataset_snapshot_id: str
    scenario_identity: str
    provenance_by_field: Mapping[str, ProvenanceType]
    catalog_ids: tuple[str, ...]
    quality_flags: tuple[str, ...] = ()
    request_lineage: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    fault_schedule_id: str | None = None

    def __post_init__(self) -> None:
        if not self.profile_id or not self.scenario_name or not self.generator_version:
            raise ValueError("scenario manifest identity fields must not be empty")
        if self.seed < 0:
            raise ValueError("scenario seed must not be negative")
        if not self.dataset_snapshot_id or not self.scenario_identity:
            raise ValueError("scenario snapshot and identity must not be empty")
        object.__setattr__(
            self,
            "provenance_by_field",
            MappingProxyType(dict(self.provenance_by_field)),
        )
        object.__setattr__(
            self,
            "request_lineage",
            MappingProxyType({key: MappingProxyType(dict(value)) for key, value in self.request_lineage.items()}),
        )
        if not self.catalog_ids:
            raise ValueError("scenario manifest must record at least one catalog id")

    def as_dict(self) -> dict[str, object]:
        return {
            "profile_id": self.profile_id,
            "scenario_name": self.scenario_name,
            "seed": self.seed,
            "generator_version": self.generator_version,
            "dataset_snapshot_id": self.dataset_snapshot_id,
            "scenario_identity": self.scenario_identity,
            "provenance_by_field": {key: value.value for key, value in self.provenance_by_field.items()},
            "catalog_ids": list(self.catalog_ids),
            "quality_flags": list(self.quality_flags),
            "request_lineage": {key: dict(value) for key, value in self.request_lineage.items()},
            "fault_schedule_id": self.fault_schedule_id,
        }

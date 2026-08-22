"""Scenario profiles for catalog-backed deterministic generation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.data_pipeline.contracts import ProvenanceType
from src.domain import ScenarioKind


@dataclass(frozen=True, slots=True)
class ScenarioProfile:
    profile_id: str
    scenario_name: str
    scenario_kind: ScenarioKind
    station_count: int
    request_count: int
    origin_count: int
    charger_catalog_id: str
    site_power_cap_kw: float
    arrival_minute_max: int
    required_energy_min_kwh: float
    required_energy_max_kwh: float
    deadline_buffer_minutes: int
    max_wait_minutes: int
    travel_min_minutes: int
    travel_max_minutes: int
    vehicle_mix: tuple[tuple[str, str], ...]
    dataset_snapshot_id: str
    generator_version: str
    behavior_provenance: ProvenanceType = ProvenanceType.PURE_SYNTHETIC
    behavior_source: str = "SYNTHETIC_PROFILE"
    behavior_template_id: str | None = None
    travel_provenance: ProvenanceType = ProvenanceType.PURE_SYNTHETIC
    travel_source: str = "SYNTHETIC_PROFILE"
    travel_matrix_id: str | None = None
    fault_profile_id: str | None = None

    def __post_init__(self) -> None:
        if not self.profile_id or not self.scenario_name:
            raise ValueError("scenario profile identity must not be empty")
        if min(self.station_count, self.request_count, self.origin_count) <= 0:
            raise ValueError("scenario profile counts must be positive")
        if self.site_power_cap_kw <= 0:
            raise ValueError("scenario profile site cap must be positive")
        if self.required_energy_min_kwh <= 0 or self.required_energy_max_kwh < self.required_energy_min_kwh:
            raise ValueError("scenario profile energy bounds are invalid")
        if self.arrival_minute_max < 0 or self.deadline_buffer_minutes <= 0 or self.max_wait_minutes < 0:
            raise ValueError("scenario profile time bounds are invalid")
        if self.travel_min_minutes < 0 or self.travel_max_minutes < self.travel_min_minutes:
            raise ValueError("scenario profile travel bounds are invalid")
        if not self.vehicle_mix:
            raise ValueError("scenario profile vehicle mix must not be empty")
        if not self.dataset_snapshot_id or not self.generator_version:
            raise ValueError("scenario profile version fields must not be empty")
        if self.behavior_provenance is ProvenanceType.PURE_SYNTHETIC and self.behavior_template_id is not None:
            raise ValueError("pure synthetic behavior must not reference an empirical template")
        if self.behavior_provenance is ProvenanceType.CALIBRATED_SYNTHETIC:
            if self.behavior_source != "ACN" or not self.behavior_template_id:
                raise ValueError("ACN calibrated behavior requires source and template id")
        elif self.behavior_provenance is not ProvenanceType.PURE_SYNTHETIC:
            raise ValueError("unsupported behavior provenance")
        if self.travel_provenance is ProvenanceType.PURE_SYNTHETIC and self.travel_matrix_id is not None:
            raise ValueError("pure synthetic travel must not reference a cached matrix")
        if self.travel_provenance is ProvenanceType.DERIVED:
            if self.travel_source != "OSRM" or not self.travel_matrix_id:
                raise ValueError("OSRM-derived travel requires source and matrix id")
        elif self.travel_provenance is not ProvenanceType.PURE_SYNTHETIC:
            raise ValueError("unsupported travel provenance")
        if self.scenario_kind is ScenarioKind.CHARGER_FAILURE and not self.fault_profile_id:
            raise ValueError("charger-failure profile requires a fault profile")
        if self.scenario_kind is not ScenarioKind.CHARGER_FAILURE and self.fault_profile_id is not None:
            raise ValueError("non-failure profile must not reference a fault profile")

    @classmethod
    def from_manifest(cls, raw: dict[str, Any]) -> ScenarioProfile:
        mix = tuple((str(item[0]), str(item[1])) for item in raw["vehicle_mix"])
        return cls(
            profile_id=str(raw["profile_id"]),
            scenario_name=str(raw["scenario_name"]),
            scenario_kind=ScenarioKind(str(raw["scenario_kind"])),
            station_count=int(raw["station_count"]),
            request_count=int(raw["request_count"]),
            origin_count=int(raw["origin_count"]),
            charger_catalog_id=str(raw["charger_catalog_id"]),
            site_power_cap_kw=float(raw["site_power_cap_kw"]),
            arrival_minute_max=int(raw["arrival_minute_max"]),
            required_energy_min_kwh=float(raw["required_energy_min_kwh"]),
            required_energy_max_kwh=float(raw["required_energy_max_kwh"]),
            deadline_buffer_minutes=int(raw["deadline_buffer_minutes"]),
            max_wait_minutes=int(raw["max_wait_minutes"]),
            travel_min_minutes=int(raw["travel_min_minutes"]),
            travel_max_minutes=int(raw["travel_max_minutes"]),
            vehicle_mix=mix,
            dataset_snapshot_id=str(raw["dataset_snapshot_id"]),
            generator_version=str(raw["generator_version"]),
            behavior_provenance=ProvenanceType(str(raw["behavior_provenance"])),
            behavior_source=str(raw.get("behavior_source", "SYNTHETIC_PROFILE")),
            behavior_template_id=(
                None if raw.get("behavior_template_id") is None else str(raw["behavior_template_id"])
            ),
            travel_provenance=ProvenanceType(str(raw.get("travel_provenance", "PURE_SYNTHETIC"))),
            travel_source=str(raw.get("travel_source", "SYNTHETIC_PROFILE")),
            travel_matrix_id=None if raw.get("travel_matrix_id") is None else str(raw["travel_matrix_id"]),
            fault_profile_id=None if raw.get("fault_profile_id") is None else str(raw["fault_profile_id"]),
        )


def catalog_smoke_profile() -> ScenarioProfile:
    return ScenarioProfile(
        profile_id="catalog_smoke",
        scenario_name="catalog_smoke",
        scenario_kind=ScenarioKind.NORMAL_DEMAND,
        station_count=3,
        request_count=6,
        origin_count=3,
        charger_catalog_id="DC_60",
        site_power_cap_kw=60.0,
        arrival_minute_max=60,
        required_energy_min_kwh=10.0,
        required_energy_max_kwh=40.0,
        deadline_buffer_minutes=150,
        max_wait_minutes=30,
        travel_min_minutes=5,
        travel_max_minutes=30,
        vehicle_mix=(("VF5", "STANDARD"), ("VF6", "PLUS"), ("VF7", "ECO"), ("VF8", "STANDARD")),
        dataset_snapshot_id="phase1-catalog-2026-08",
        generator_version="phase1.0",
    )

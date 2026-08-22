"""Catalog-backed deterministic ScenarioConfig generation."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass

from src.data_pipeline.catalogs.charger import charger_by_id
from src.data_pipeline.catalogs.vehicle import vehicle_by_id
from src.data_pipeline.contracts import (
    CanonicalConnectorType,
    ProvenanceType,
    ScenarioManifest,
)
from src.data_pipeline.domain_mapping import map_request, map_station
from src.data_pipeline.faults import FaultProfile, FaultSchedule, ReliabilitySource, generate_fault_schedule
from src.data_pipeline.profiles import ScenarioProfile
from src.data_pipeline.templates import EmpiricalSessionTemplate
from src.data_pipeline.travel import SyntheticTravelMatrixProvider, TravelMatrixProvider
from src.data_pipeline.validation import validate_scenario_config
from src.domain import ScenarioConfig


@dataclass(frozen=True, slots=True)
class NamedRngStreams:
    seed: int

    def stream(self, name: str) -> random.Random:
        if not name:
            raise ValueError("RNG stream name must not be empty")
        material = f"p036-rng-v1:{self.seed}:{name}".encode()
        derived_seed = int.from_bytes(hashlib.sha256(material).digest()[:8], "big")
        return random.Random(derived_seed)


@dataclass(frozen=True, slots=True)
class GeneratedScenario:
    config: ScenarioConfig
    manifest: ScenarioManifest
    fault_schedule: FaultSchedule | None = None


class CatalogBackedScenarioProvider:
    def __init__(
        self,
        profile: ScenarioProfile,
        vehicles: tuple,
        chargers: tuple,
        session_template: EmpiricalSessionTemplate | None = None,
        travel_provider: TravelMatrixProvider | None = None,
        fault_profile: FaultProfile | None = None,
        reliability_source: ReliabilitySource | None = None,
    ) -> None:
        self.profile = profile
        self.vehicles = vehicles
        self.chargers = chargers
        self.session_template = session_template
        self.travel_provider = travel_provider or SyntheticTravelMatrixProvider(
            profile.travel_min_minutes, profile.travel_max_minutes
        )
        self.fault_profile = fault_profile
        self.reliability_source = reliability_source
        if profile.travel_provenance is ProvenanceType.DERIVED and travel_provider is None:
            raise ValueError("OSRM-derived profile requires a travel matrix provider")
        if (
            profile.travel_provenance is ProvenanceType.DERIVED
            and hasattr(travel_provider, "matrix")
            and travel_provider.matrix.matrix_id != profile.travel_matrix_id
        ):
            raise ValueError("travel provider matrix does not match profile travel_matrix_id")
        if profile.fault_profile_id is not None:
            if fault_profile is None or fault_profile.fault_profile_id != profile.fault_profile_id:
                raise ValueError("failure profile requires its matching fault profile")
            if reliability_source is None:
                raise ValueError("failure profile requires a reliability source")
        elif fault_profile is not None or reliability_source is not None:
            raise ValueError("non-failure profile must not receive fault calibration inputs")
        charger_by_id(chargers, profile.charger_catalog_id)
        if not self.vehicles or not self.chargers:
            raise ValueError("catalog-backed provider requires non-empty catalogs")
        if profile.behavior_provenance is ProvenanceType.CALIBRATED_SYNTHETIC:
            if session_template is None or session_template.template_id != profile.behavior_template_id:
                raise ValueError("calibrated profile requires its matching empirical session template")

    def generate(self, seed: int) -> GeneratedScenario:
        if seed < 0:
            raise ValueError("scenario seed must not be negative")
        streams = NamedRngStreams(seed)
        vehicle_rng = streams.stream("vehicle_rng")
        session_rng = streams.stream("session_rng")
        origin_rng = streams.stream("origin_rng")
        travel_rng = streams.stream("travel_rng")
        selected_charger = charger_by_id(self.chargers, self.profile.charger_catalog_id)
        if selected_charger.connector_type is not CanonicalConnectorType.CCS2_DC:
            raise ValueError("catalog smoke provider currently requires a CCS2 DC charger")
        stations = tuple(
            map_station(
                f"station-{index:03d}",
                self.profile.site_power_cap_kw,
                (selected_charger,),
            )
            for index in range(1, self.profile.station_count + 1)
        )
        origin_ids = tuple(f"origin-{origin_number:03d}" for origin_number in range(1, self.profile.origin_count + 1))
        station_ids = tuple(station.id for station in stations)
        matrix_origin_ids = tuple(dict.fromkeys((*origin_ids, *station_ids))) if self.fault_profile else origin_ids
        travel_matrix = self.travel_provider.resolve(matrix_origin_ids, station_ids, travel_rng)
        workload = []
        lineage_session_ids: list[str] = []
        for index in range(1, self.profile.request_count + 1):
            vehicle_key = vehicle_rng.choice(self.profile.vehicle_mix)
            vehicle = vehicle_by_id(self.vehicles, *vehicle_key)
            observation = None
            if self.session_template is not None:
                capacity = vehicle.usable_battery_capacity_kwh or vehicle.battery_capacity_published_kwh
                compatible = tuple(
                    item
                    for item in self.session_template.observations
                    if capacity is None or item.required_energy_kwh <= capacity
                )
                if not compatible:
                    raise ValueError(f"no empirical observation fits vehicle {vehicle.vehicle_model}/{vehicle.variant}")
                observation = session_rng.choice(compatible)
                lineage_session_ids.append(observation.source_session_id)
                arrival = observation.arrival_minute
                energy = observation.required_energy_kwh
                deadline = arrival + round(observation.requested_available_minutes)
            else:
                arrival = session_rng.randint(0, self.profile.arrival_minute_max)
                energy = round(
                    session_rng.uniform(
                        self.profile.required_energy_min_kwh,
                        self.profile.required_energy_max_kwh,
                    ),
                    2,
                )
                deadline = arrival + self.profile.deadline_buffer_minutes
            origin = f"origin-{origin_rng.randint(1, self.profile.origin_count):03d}"
            workload.append(
                map_request(
                    request_id=f"{self.profile.profile_id}-request-{index:03d}",
                    origin_id=origin,
                    vehicle=vehicle,
                    connector_type=CanonicalConnectorType.CCS2_DC,
                    required_energy_kwh=energy,
                    arrival_minute=arrival,
                    deadline_minute=deadline,
                    max_wait_minutes=self.profile.max_wait_minutes,
                )
            )
        fault_schedule = None
        fault_events = ()
        recovery_events = ()
        if self.fault_profile is not None:
            fault_schedule = generate_fault_schedule(
                self.fault_profile,
                stations,
                seed=seed,
                dataset_snapshot_id=self.profile.dataset_snapshot_id,
                generator_version=self.profile.generator_version,
                source=self.reliability_source,
            )
            fault_events = fault_schedule.domain_events
            recovery_events = fault_schedule.domain_recovery_events
        config = ScenarioConfig(
            kind=self.profile.scenario_kind,
            seed=seed,
            stations=stations,
            travel_time_matrix=travel_matrix,
            workload=tuple(workload),
            charger_failure_events=fault_events,
            charger_recovery_events=recovery_events,
        )
        validate_scenario_config(config)
        identity_payload = {
            "dataset_snapshot_id": self.profile.dataset_snapshot_id,
            "generator_version": self.profile.generator_version,
            "profile_id": self.profile.profile_id,
            "scenario_name": self.profile.scenario_name,
            "seed": seed,
            "stations": [
                (s.id, s.site_power_cap_kw, [(c.id, c.connector_type.value, c.max_power_kw) for c in s.chargers])
                for s in config.stations
            ],
            "workload": [
                (
                    r.id,
                    r.origin_id,
                    r.required_connector_type.value,
                    r.required_energy_kwh,
                    r.max_charge_power_kw,
                    r.arrival_minute,
                    r.deadline_minute,
                    r.max_wait_minutes,
                )
                for r in config.workload
            ],
            "travel": {origin: dict(times) for origin, times in config.travel_time_matrix.minutes_by_origin.items()},
        }
        identity = hashlib.sha256(
            json.dumps(identity_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        manifest = ScenarioManifest(
            profile_id=self.profile.profile_id,
            scenario_name=self.profile.scenario_name,
            seed=seed,
            generator_version=self.profile.generator_version,
            dataset_snapshot_id=self.profile.dataset_snapshot_id,
            scenario_identity=identity,
            provenance_by_field={
                "vehicle_catalog": ProvenanceType.REAL,
                "charger_catalog": ProvenanceType.REAL,
                "arrival_minute": self.profile.behavior_provenance,
                "required_energy_kwh": self.profile.behavior_provenance,
                "deadline_minute": self.profile.behavior_provenance,
                "travel_time": self.profile.travel_provenance,
                "site_power_cap_kw": ProvenanceType.PURE_SYNTHETIC,
            },
            catalog_ids=tuple(
                sorted(
                    {
                        self.profile.charger_catalog_id,
                        *(f"{model}/{variant}" for model, variant in self.profile.vehicle_mix),
                    }
                )
            ),
            request_lineage={
                request.id: {
                    "behavior_source": self.profile.behavior_source,
                    "template_id": self.profile.behavior_template_id or "none",
                    "source_session_id": (
                        lineage_session_ids[index - 1] if self.session_template is not None else "none"
                    ),
                }
                for index, request in enumerate(config.workload, start=1)
            },
            fault_schedule_id=fault_schedule.fault_schedule_id if fault_schedule is not None else None,
        )
        return GeneratedScenario(config, manifest, fault_schedule)

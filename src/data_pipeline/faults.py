"""Reliability evidence, canonical fault schedules and runtime mapping."""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from src.data_pipeline.contracts import ProvenanceRecord, ProvenanceType
from src.domain import ChargerFailureEvent, ChargerRecoveryEvent, Station


class FaultMode(StrEnum):
    CONNECTOR_FAILURE = "CONNECTOR_FAILURE"
    COMMUNICATION_FAILURE = "COMMUNICATION_FAILURE"
    SESSION_INITIATION_FAILURE = "SESSION_INITIATION_FAILURE"
    POWER_DELIVERY_FAILURE = "POWER_DELIVERY_FAILURE"
    CHARGER_UNAVAILABLE = "CHARGER_UNAVAILABLE"
    UNKNOWN = "UNKNOWN"


class FaultSeverity(StrEnum):
    MINOR = "MINOR"
    SERVICE_BLOCKING = "SERVICE_BLOCKING"
    FULL_OUTAGE = "FULL_OUTAGE"


@dataclass(frozen=True, slots=True)
class ReliabilitySource:
    source_id: str
    source_name: str
    source_type: str
    source_date: str
    source_version: str | None
    source_reference: str
    dataset_snapshot_id: str
    provenance_type: ProvenanceType
    evidence_scope: str
    applicability_notes: str
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.source_id or not self.source_name or not self.dataset_snapshot_id:
            raise ValueError("reliability source identity must not be empty")
        if not self.evidence_scope or not self.applicability_notes:
            raise ValueError("reliability source scope must be explicit")

    def as_dict(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "source_name": self.source_name,
            "source_type": self.source_type,
            "source_date": self.source_date,
            "source_version": self.source_version,
            "source_reference": self.source_reference,
            "dataset_snapshot_id": self.dataset_snapshot_id,
            "provenance_type": self.provenance_type.value,
            "evidence_scope": self.evidence_scope,
            "applicability_notes": self.applicability_notes,
            "quality_flags": list(self.quality_flags),
        }


@dataclass(frozen=True, slots=True)
class CanonicalFaultEvent:
    event_id: str
    charger_id: str
    station_id: str
    fault_mode: FaultMode
    severity: FaultSeverity
    affected_resource_type: str
    service_effect: str
    physical_effect: str
    recoverable: bool
    expected_recovery_class: str
    fault_start_minute: int
    recovery_duration_minutes: int | None
    category_provenance: ProvenanceRecord
    timing_provenance: ProvenanceRecord
    recovery_provenance: ProvenanceRecord
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.event_id or not self.station_id or not self.charger_id:
            raise ValueError("fault event identity must not be empty")
        if self.affected_resource_type != "CHARGER":
            raise ValueError("Phase 4 currently targets charger resources")
        if self.fault_start_minute < 0:
            raise ValueError("fault start must not be negative")
        if self.recovery_duration_minutes is not None and self.recovery_duration_minutes < 0:
            raise ValueError("recovery duration must not be negative")
        if not self.recoverable and self.recovery_duration_minutes is not None:
            raise ValueError("non-recoverable fault must not have recovery duration")

    @property
    def recovery_minute(self) -> int | None:
        if self.recovery_duration_minutes is None:
            return None
        return self.fault_start_minute + self.recovery_duration_minutes

    def to_domain_event(self) -> ChargerFailureEvent:
        return ChargerFailureEvent(self.station_id, self.charger_id, self.fault_start_minute)


@dataclass(frozen=True, slots=True)
class FaultProfile:
    fault_profile_id: str
    fault_count: int
    fault_mode: FaultMode
    severity: FaultSeverity
    timing_minute_min: int
    timing_minute_max: int
    recovery_duration_minutes: int | None
    category_provenance: ProvenanceType
    timing_provenance: ProvenanceType
    recovery_provenance: ProvenanceType
    source_id: str
    collision_policy: str = "FORBID_OVERLAP"

    def __post_init__(self) -> None:
        if not self.fault_profile_id or not self.source_id:
            raise ValueError("fault profile identity must not be empty")
        if self.fault_count < 0 or self.timing_minute_min < 0 or self.timing_minute_max < self.timing_minute_min:
            raise ValueError("fault profile bounds are invalid")
        if self.recovery_duration_minutes is not None and self.recovery_duration_minutes <= 0:
            raise ValueError("recovery duration must be positive when provided")
        if self.collision_policy != "FORBID_OVERLAP":
            raise ValueError("unsupported fault collision policy")
        if self.category_provenance is not ProvenanceType.CALIBRATED_SYNTHETIC:
            raise ValueError("fault category must be evidence-grounded calibrated synthetic")
        if self.timing_provenance is not ProvenanceType.PURE_SYNTHETIC:
            raise ValueError("Phase 4 exact fault timing must be pure synthetic")


@dataclass(frozen=True, slots=True)
class FaultSchedule:
    fault_schedule_id: str
    fault_profile_id: str
    events: tuple[CanonicalFaultEvent, ...]
    scenario_seed: int
    generator_version: str
    dataset_snapshot_id: str

    def __post_init__(self) -> None:
        event_ids = [event.event_id for event in self.events]
        if len(event_ids) != len(set(event_ids)):
            raise ValueError("fault event IDs must be unique")
        for first_index, first in enumerate(self.events):
            first_end = first.recovery_minute or first.fault_start_minute
            for second in self.events[first_index + 1 :]:
                second_end = second.recovery_minute or second.fault_start_minute
                same_charger = first.charger_id == second.charger_id
                overlaps = first.fault_start_minute < second_end and second.fault_start_minute < first_end
                if same_charger and overlaps:
                    raise ValueError("fault schedule contains overlapping faults on one charger")

    @property
    def domain_events(self) -> tuple[ChargerFailureEvent, ...]:
        return tuple(event.to_domain_event() for event in self.events)

    @property
    def domain_recovery_events(self) -> tuple[ChargerRecoveryEvent, ...]:
        """Expose only explicit recoveries; non-recoverable faults remain faulted."""
        return tuple(
            ChargerRecoveryEvent(event.station_id, event.charger_id, event.recovery_minute)
            for event in self.events
            if event.recovery_minute is not None
        )

    def quality_report(self) -> dict[str, object]:
        durations = [
            event.recovery_duration_minutes for event in self.events if event.recovery_duration_minutes is not None
        ]
        return {
            "fault_schedule_id": self.fault_schedule_id,
            "fault_profile_id": self.fault_profile_id,
            "scenario_seed": self.scenario_seed,
            "generator_version": self.generator_version,
            "dataset_snapshot_id": self.dataset_snapshot_id,
            "scenario_controlled_frequency": True,
            "exact_event_frequency_is_not_observed_failure_rate": True,
            "scenario_count": 1,
            "fault_count": len(self.events),
            "category_counts": dict(Counter(event.fault_mode.value for event in self.events)),
            "severity_counts": dict(Counter(event.severity.value for event in self.events)),
            "affected_station_count": len({event.station_id for event in self.events}),
            "affected_charger_count": len({event.charger_id for event in self.events}),
            "recovery_duration_minutes": durations,
        }


def reliability_source_from_manifest(raw: Mapping[str, object]) -> ReliabilitySource:
    return ReliabilitySource(
        source_id=str(raw["source_id"]),
        source_name=str(raw["source_name"]),
        source_type=str(raw["source_type"]),
        source_date=str(raw["source_date"]),
        source_version=None if raw.get("source_version") is None else str(raw["source_version"]),
        source_reference=str(raw["source_reference"]),
        dataset_snapshot_id=str(raw["dataset_snapshot_id"]),
        provenance_type=ProvenanceType(str(raw["provenance_type"])),
        evidence_scope=str(raw["evidence_scope"]),
        applicability_notes=str(raw["applicability_notes"]),
        quality_flags=tuple(str(flag) for flag in raw.get("quality_flags", [])),
    )


def generate_fault_schedule(
    profile: FaultProfile,
    stations: Sequence[Station],
    *,
    seed: int,
    dataset_snapshot_id: str,
    generator_version: str,
    source: ReliabilitySource,
) -> FaultSchedule:
    if source.source_id != profile.source_id:
        raise ValueError("fault profile source does not match reliability source")
    chargers = [(station.id, charger.id) for station in stations for charger in station.chargers]
    if profile.fault_count > len(chargers):
        raise ValueError("fault count exceeds available chargers")
    material = f"p036-fault-rng-v1:{seed}:{profile.fault_profile_id}".encode()
    rng = random.Random(int.from_bytes(hashlib.sha256(material).digest()[:8], "big"))
    selected = rng.sample(chargers, profile.fault_count)
    category_provenance = ProvenanceRecord(
        profile.category_provenance,
        "RELIABILITY_EVIDENCE",
        source.source_name,
        source.dataset_snapshot_id,
        source_version=source.source_version,
        transformation="evidence taxonomy mapped to bounded runtime fault category",
        transformation_version="phase4.0",
        synthetic_flag=True,
        synthetic_reason="category is calibrated, not a replayed local event",
        quality_flags=source.quality_flags,
    )
    timing_provenance = ProvenanceRecord(
        profile.timing_provenance,
        "SCENARIO_GENERATOR",
        "P-036 fault profile",
        dataset_snapshot_id,
        transformation="seeded fault timing selection",
        transformation_version="phase4.0",
        synthetic_flag=True,
        synthetic_reason="exact event timing is scenario-controlled",
    )
    recovery_provenance = ProvenanceRecord(
        profile.recovery_provenance,
        "FAULT_PROFILE",
        source.source_name,
        source.dataset_snapshot_id,
        transformation="fault recovery sensitivity value",
        transformation_version="phase4.0",
        synthetic_flag=profile.recovery_provenance
        in {ProvenanceType.CALIBRATED_SYNTHETIC, ProvenanceType.PURE_SYNTHETIC},
        synthetic_reason="scenario sensitivity value"
        if profile.recovery_provenance is ProvenanceType.PURE_SYNTHETIC
        else "evidence-grounded recovery class",
    )
    events = []
    for index, (station_id, charger_id) in enumerate(selected, start=1):
        minute = rng.randint(profile.timing_minute_min, profile.timing_minute_max)
        events.append(
            CanonicalFaultEvent(
                event_id=f"{profile.fault_profile_id}-event-{index:03d}",
                charger_id=charger_id,
                station_id=station_id,
                fault_mode=profile.fault_mode,
                severity=profile.severity,
                affected_resource_type="CHARGER",
                service_effect="cannot_accept_new_sessions",
                physical_effect="charging_power_zero",
                recoverable=profile.recovery_duration_minutes is not None,
                expected_recovery_class="FIXED_SENSITIVITY" if profile.recovery_duration_minutes else "UNKNOWN",
                fault_start_minute=minute,
                recovery_duration_minutes=profile.recovery_duration_minutes,
                category_provenance=category_provenance,
                timing_provenance=timing_provenance,
                recovery_provenance=recovery_provenance,
            )
        )
    identity = hashlib.sha256(
        json.dumps(
            {
                "dataset_snapshot_id": dataset_snapshot_id,
                "generator_version": generator_version,
                "fault_profile_id": profile.fault_profile_id,
                "seed": seed,
                "events": [(event.station_id, event.charger_id, event.fault_start_minute) for event in events],
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return FaultSchedule(
        identity, profile.fault_profile_id, tuple(events), seed, generator_version, dataset_snapshot_id
    )


def write_fault_quality_report(schedule: FaultSchedule, path: str | Path) -> None:
    location = Path(path)
    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_text(json.dumps(schedule.quality_report(), indent=2, sort_keys=True), encoding="utf-8")

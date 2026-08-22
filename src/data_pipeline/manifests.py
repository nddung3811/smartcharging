"""JSON manifest loading and validation for the Phase 1 data lane."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.data_pipeline.contracts import ProvenanceType
from src.data_pipeline.faults import FaultMode, FaultProfile, FaultSeverity, reliability_source_from_manifest
from src.data_pipeline.profiles import ScenarioProfile


class ManifestError(ValueError):
    """A source/profile manifest is incomplete or malformed."""


def load_json_manifest(path: str | Path) -> dict[str, Any]:
    location = Path(path)
    try:
        value = json.loads(location.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ManifestError(f"cannot load manifest: {location}") from error
    if not isinstance(value, dict):
        raise ManifestError("manifest root must be an object")
    return value


def load_profile_manifest(path: str | Path, profile_id: str) -> ScenarioProfile:
    document = load_json_manifest(path)
    profiles = document.get("profiles")
    if not isinstance(profiles, list):
        raise ManifestError("profile manifest requires a profiles list")
    raw = next((item for item in profiles if isinstance(item, dict) and item.get("profile_id") == profile_id), None)
    if raw is None:
        raise ManifestError(f"profile is not present: {profile_id}")
    required = {
        "profile_id",
        "scenario_name",
        "scenario_kind",
        "station_count",
        "request_count",
        "origin_count",
        "charger_catalog_id",
        "site_power_cap_kw",
        "arrival_minute_max",
        "required_energy_min_kwh",
        "required_energy_max_kwh",
        "deadline_buffer_minutes",
        "max_wait_minutes",
        "travel_min_minutes",
        "travel_max_minutes",
        "vehicle_mix",
        "dataset_snapshot_id",
        "generator_version",
        "behavior_provenance",
    }
    missing = required.difference(raw)
    if missing:
        raise ManifestError(f"profile is missing fields: {', '.join(sorted(missing))}")
    try:
        return ScenarioProfile.from_manifest(raw)
    except (KeyError, TypeError, ValueError) as error:
        raise ManifestError(f"profile has invalid fields: {profile_id}") from error


def load_source_manifest(path: str | Path) -> tuple[dict[str, Any], ...]:
    document = load_json_manifest(path)
    sources = document.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ManifestError("source manifest requires a non-empty sources list")
    normalized: list[dict[str, Any]] = []
    required = {"source_name", "source_type", "provenance_type", "dataset_snapshot_id", "source_version"}
    for raw in sources:
        if not isinstance(raw, dict):
            raise ManifestError("source manifest entries must be objects")
        missing = required.difference(raw)
        if missing:
            raise ManifestError(f"source entry is missing fields: {', '.join(sorted(missing))}")
        try:
            provenance = ProvenanceType(str(raw["provenance_type"]))
        except ValueError as error:
            raise ManifestError(f"unknown source provenance: {raw.get('provenance_type')}") from error
        if provenance in {ProvenanceType.CALIBRATED_SYNTHETIC, ProvenanceType.PURE_SYNTHETIC} and not raw.get(
            "synthetic_reason"
        ):
            raise ManifestError("synthetic source entries require synthetic_reason")
        normalized.append(dict(raw))
    return tuple(normalized)


def load_reliability_manifest(path: str | Path) -> tuple[dict[str, Any], ...]:
    document = load_json_manifest(path)
    sources = document.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ManifestError("reliability manifest requires a non-empty sources list")
    normalized = []
    for raw in sources:
        if not isinstance(raw, dict):
            raise ManifestError("reliability source entries must be objects")
        try:
            reliability_source_from_manifest(raw)
        except (KeyError, TypeError, ValueError) as error:
            raise ManifestError("reliability source entry is malformed") from error
        normalized.append(dict(raw))
    return tuple(normalized)


def load_fault_profile_manifest(path: str | Path, fault_profile_id: str) -> FaultProfile:
    document = load_json_manifest(path)
    profiles = document.get("profiles")
    if not isinstance(profiles, list):
        raise ManifestError("fault profile manifest requires a profiles list")
    raw = next(
        (item for item in profiles if isinstance(item, dict) and item.get("fault_profile_id") == fault_profile_id), None
    )
    if raw is None:
        raise ManifestError(f"fault profile is not present: {fault_profile_id}")
    try:
        return FaultProfile(
            fault_profile_id=str(raw["fault_profile_id"]),
            fault_count=int(raw["fault_count"]),
            fault_mode=FaultMode(str(raw["fault_mode"])),
            severity=FaultSeverity(str(raw["severity"])),
            timing_minute_min=int(raw["timing_minute_min"]),
            timing_minute_max=int(raw["timing_minute_max"]),
            recovery_duration_minutes=None
            if raw.get("recovery_duration_minutes") is None
            else int(raw["recovery_duration_minutes"]),
            category_provenance=ProvenanceType(str(raw["category_provenance"])),
            timing_provenance=ProvenanceType(str(raw["timing_provenance"])),
            recovery_provenance=ProvenanceType(str(raw["recovery_provenance"])),
            source_id=str(raw["source_id"]),
            collision_policy=str(raw.get("collision_policy", "FORBID_OVERLAP")),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ManifestError(f"fault profile has invalid fields: {fault_profile_id}") from error

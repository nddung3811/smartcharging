from __future__ import annotations

import hashlib
from pathlib import Path

from src.data_pipeline.adapters.acn import (
    ACNSnapshotManifest,
    load_raw_records,
    normalize_acn_records,
    write_normalized_sessions_jsonl,
    write_quality_report,
)
from src.data_pipeline.catalogs.charger import default_charger_catalog
from src.data_pipeline.catalogs.vehicle import default_vehicle_catalog
from src.data_pipeline.contracts import ProvenanceType
from src.data_pipeline.manifests import load_profile_manifest
from src.data_pipeline.scenario_generator import CatalogBackedScenarioProvider
from src.data_pipeline.templates import build_empirical_session_template

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "acn" / "minimal_sessions.jsonl"
PROFILE_MANIFEST = ROOT / "data" / "manifests" / "profiles.json"


def _normalized():
    records = load_raw_records(FIXTURE)
    snapshot = ACNSnapshotManifest(
        "acn-caltech-recorded-fixture-2026-08",
        "ACN recorded minimal fixture",
        "2026-08-21T00:00:00+00:00",
        {"site": "CALTECH", "fixture": True},
        "recorded-fixture",
        len(records),
        hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
    )
    return normalize_acn_records(records, snapshot=snapshot), snapshot


def test_acn_normalization_preserves_field_semantics_and_quality_flags(tmp_path: Path) -> None:
    result, _snapshot = _normalized()

    assert result.quality_report.total_sessions == 4
    assert result.quality_report.missing_kwh_requested == 1
    assert result.quality_report.missing_done_charging_time == 1
    assert result.quality_report.invalid_timestamp_order == 1
    assert result.quality_report.usable_for_dwell == 3
    assert result.quality_report.usable_for_joint_template == 2
    invalid = next(item for item in result.sessions if item.session_id == "acn-004")
    assert "INVALID_TIMESTAMP_ORDER" in invalid.quality_flags
    assert invalid.physical_dwell_minutes is None
    complete = next(item for item in result.sessions if item.session_id == "acn-001")
    assert complete.done_charging_time != complete.disconnect_time
    assert complete.kwh_delivered != complete.kwh_requested
    assert complete.original_timestamps["connectionTime"].endswith("-08:00")

    write_quality_report(result.quality_report, tmp_path / "quality")
    write_normalized_sessions_jsonl(result.sessions, tmp_path / "processed" / "sessions.jsonl")
    assert (tmp_path / "quality" / "quality.json").exists()
    assert (tmp_path / "quality" / "quality.md").exists()
    assert (tmp_path / "processed" / "sessions.jsonl").read_text(encoding="utf-8").count("session_id") == 4


def test_empirical_template_is_joint_and_uses_minutes_available_fallback() -> None:
    result, snapshot = _normalized()
    template = build_empirical_session_template(
        result.sessions,
        template_id="acn_caltech_smoke_v1",
        dataset_snapshot_id=snapshot.dataset_snapshot_id,
        source_name=snapshot.source_name,
    )

    assert len(template.observations) == 2
    assert {item.source_session_id for item in template.observations} == {"acn-001", "acn-003"}
    assert template.provenance_type is ProvenanceType.REAL
    assert any(item.requested_available_minutes == 150 for item in template.observations)


def test_acn_calibrated_profile_generates_calibrated_synthetic_requests() -> None:
    result, snapshot = _normalized()
    template = build_empirical_session_template(
        result.sessions,
        template_id="acn_caltech_smoke_v1",
        dataset_snapshot_id=snapshot.dataset_snapshot_id,
        source_name=snapshot.source_name,
    )
    profile = load_profile_manifest(PROFILE_MANIFEST, "acn_calibrated_smoke")
    provider = CatalogBackedScenarioProvider(
        profile,
        default_vehicle_catalog(),
        default_charger_catalog(),
        session_template=template,
    )
    generated = provider.generate(19)

    assert generated.manifest.provenance_by_field["required_energy_kwh"] is ProvenanceType.CALIBRATED_SYNTHETIC
    assert generated.manifest.provenance_by_field["arrival_minute"] is ProvenanceType.CALIBRATED_SYNTHETIC
    assert set(generated.manifest.request_lineage) == {item.id for item in generated.config.workload}
    assert all(
        lineage["source_session_id"] in {"acn-001", "acn-003"}
        for lineage in generated.manifest.request_lineage.values()
    )
    assert all(20.0 <= item.required_energy_kwh <= 30.0 for item in generated.config.workload)


def test_acn_calibrated_generation_is_deterministic() -> None:
    result, snapshot = _normalized()
    template = build_empirical_session_template(
        result.sessions,
        template_id="acn_caltech_smoke_v1",
        dataset_snapshot_id=snapshot.dataset_snapshot_id,
        source_name=snapshot.source_name,
    )
    profile = load_profile_manifest(PROFILE_MANIFEST, "acn_calibrated_smoke")
    provider = CatalogBackedScenarioProvider(profile, default_vehicle_catalog(), default_charger_catalog(), template)
    first = provider.generate(23)
    second = provider.generate(23)
    assert first.config == second.config
    assert first.manifest == second.manifest

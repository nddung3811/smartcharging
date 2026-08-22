from __future__ import annotations

from pathlib import Path

import pytest

from src.application.e2e_state import InMemoryAuthoritativeNetworkState
from src.data_pipeline.adapters.vinuni import (
    DataClassification,
    VinUniSnapshotManifest,
    discover_vinuni_schema,
    normalize_vinuni_session,
    pseudonymous_actor_id,
)
from src.data_pipeline.contracts import ProvenanceType
from src.data_pipeline.telemetry import ReconciliationResult, TelemetryRuntimeIngestor, replay_jsonl_events
from src.data_pipeline.telemetry.replay import canonicalize_replay_record
from src.domain import Charger, ChargerStatus, ConnectorType, Station
from src.product.demo import ProductDemoService
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    StationRuntimeState,
)


def _owner() -> InMemoryAuthoritativeNetworkState:
    states = tuple(
        StationRuntimeState(
            614,
            Station(station_id, 60.0, [Charger(charger_id, ConnectorType.CCS2, 60.0, ChargerStatus.AVAILABLE)]),
            (),
            ReferencePlan.empty(),
            PlanSource.NONE,
            GuaranteeStatus.NONE,
            (),
            1,
            RollingOptimizationConfig(15, 120),
        )
        for station_id, charger_id in (("station-a", "A-01"), ("station-b", "B-01"))
    )
    return InMemoryAuthoritativeNetworkState(
        states,
        {
            "origin-campus": {"station-a": 5, "station-b": 8},
            "station-a": {"station-a": 0, "station-b": 5},
            "station-b": {"station-a": 5, "station-b": 0},
        },
    )


def test_vinuni_adapter_drops_unmapped_pii_and_uses_keyed_pseudonym() -> None:
    snapshot = VinUniSnapshotManifest(
        "vinuni-test-fixture-1",
        "TEST FIXTURE ONLY",
        None,
        "2026-08-22T00:00:00+00:00",
        "test-v1",
        1,
        "a" * 64,
        DataClassification.UNKNOWN,
        True,
        provenance_type=ProvenanceType.PURE_SYNTHETIC,
        synthetic_reason="project-authored test record; no approved VinUni data available",
    )
    session = normalize_vinuni_session(
        {
            "session": "s-1",
            "connected": "2026-08-22T08:00:00+00:00",
            "requested": 12.5,
            "student_id": "private-123",
            "email": "person@example.test",
        },
        field_map={"session_id": "session", "connection_time": "connected", "kwh_requested": "requested"},
        snapshot=snapshot,
    )

    assert session.provenance.provenance_type is ProvenanceType.PURE_SYNTHETIC
    assert "student_id" not in session.original_timestamps
    assert pseudonymous_actor_id("private-123", "secret-a") != pseudonymous_actor_id("private-123", "secret-b")
    assert len(pseudonymous_actor_id("private-123", "secret-a")) == 64
    report = discover_vinuni_schema(
        ({"session": "s-1", "connected": "now", "student_id": "private-123"},),
        field_map={"session_id": "session", "connection_time": "connected"},
    )
    assert report.unmapped_fields == ("student_id",)
    assert report.missing_canonical_fields == ()


def test_replay_fault_recovery_dedup_and_stale_protection() -> None:
    events = replay_jsonl_events(
        Path("data/demo/telemetry/ocpp_like_replay.jsonl"), snapshot_id="phase6-test-replay"
    )
    ingestor = TelemetryRuntimeIngestor(_owner())

    assert events[0].provenance.provenance_type is ProvenanceType.PURE_SYNTHETIC
    assert ingestor.ingest(events[0]).result is ReconciliationResult.APPLIED
    assert ingestor._owner.station_state("station-a").station.chargers[0].status is ChargerStatus.FAULTED
    assert ingestor._owner.latest_network_state("origin-campus").snapshot.stations[0].station.chargers[0].status is (
        ChargerStatus.FAULTED
    )
    assert ingestor.ingest(events[0]).result is ReconciliationResult.DUPLICATE
    assert ingestor.ingest(events[1]).result is ReconciliationResult.APPLIED
    assert ingestor._owner.station_state("station-a").station.chargers[0].status is ChargerStatus.AVAILABLE

    stale = canonicalize_replay_record(
        {
            "station_id": "station-a",
            "charger_id": "A-01",
            "event_type": "FAULT_OBSERVED",
            "source_timestamp": "2026-08-22T10:14:00+00:00",
            "received_timestamp": "2026-08-22T10:17:00+00:00",
            "runtime_minute": 617,
        },
        snapshot_id="phase6-test-replay",
    )
    assert ingestor.ingest(stale).result is ReconciliationResult.STALE


def test_unknown_resource_is_quarantined_without_runtime_mutation() -> None:
    ingestor = TelemetryRuntimeIngestor(_owner())
    event = canonicalize_replay_record(
        {
            "station_id": "station-a",
            "charger_id": "unknown-charger",
            "event_type": "FAULT_OBSERVED",
            "source_timestamp": "2026-08-22T10:15:00+00:00",
            "received_timestamp": "2026-08-22T10:15:00+00:00",
            "runtime_minute": 615,
        },
        snapshot_id="phase6-test-replay",
    )

    assert ingestor.ingest(event).result is ReconciliationResult.UNKNOWN_RESOURCE
    assert ingestor._owner.station_state("station-a").station.chargers[0].status is ChargerStatus.AVAILABLE
    assert ingestor.report()[ReconciliationResult.UNKNOWN_RESOURCE.value] == 1


def test_product_telemetry_replay_is_explicit_and_offline() -> None:
    service = ProductDemoService(runtime_mode="telemetry_replay")
    outcomes = service.replay_telemetry()

    assert [outcome["result"] for outcome in outcomes] == ["APPLIED", "APPLIED"]
    assert service.snapshot()["data_profile"]["runtime_mode"] == "telemetry_replay"
    assert service.snapshot()["stations"][0]["chargers"][0]["status"] == "AVAILABLE"


def test_product_rejects_unapproved_live_telemetry_mode() -> None:
    with pytest.raises(ValueError, match="simulation or telemetry_replay"):
        ProductDemoService(runtime_mode="live_telemetry")

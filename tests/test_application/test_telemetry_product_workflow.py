from __future__ import annotations

import json
from pathlib import Path

from src.application.e2e_state import InMemoryAuthoritativeNetworkState
from src.domain import Charger, ChargerStatus, ConnectorType, Station
from src.product.demo import ProductDemoService, ProductRequest
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)


def _state(
    station_id: str,
    charger_id: str,
    *,
    session: RuntimeSession | None = None,
    charger_status: ChargerStatus = ChargerStatus.AVAILABLE,
) -> StationRuntimeState:
    return StationRuntimeState(
        614,
        Station(station_id, 120.0, [Charger(charger_id, ConnectorType.CCS2, 60.0, charger_status)]),
        () if session is None else (session,),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        1,
        RollingOptimizationConfig(15, 600),
    )


def _active_owner(*, alternatives_available: bool = True) -> InMemoryAuthoritativeNetworkState:
    session = RuntimeSession(
        "RQ-TELEMETRY",
        "station-a",
        ConnectorType.CCS2,
        600,
        900,
        930,
        20.0,
        60.0,
        RuntimePhase.CONNECTED_CHARGING,
        ServiceStatus.PROTECTED,
        "A-01",
    )
    alternative_status = ChargerStatus.AVAILABLE if alternatives_available else ChargerStatus.FAULTED
    states = (
        _state("station-a", "A-01", session=session),
        _state("station-b", "B-01", charger_status=alternative_status),
        _state("station-c", "C-02", charger_status=alternative_status),
    )
    travel = {
        "origin-campus": {"station-a": 5, "station-b": 8, "station-c": 10},
        "station-a": {"station-a": 0, "station-b": 8, "station-c": 10},
        "station-b": {"station-a": 8, "station-b": 0, "station-c": 5},
        "station-c": {"station-a": 10, "station-b": 5, "station-c": 0},
    }
    return InMemoryAuthoritativeNetworkState(states, travel)


def _service(*, alternatives_available: bool = True) -> ProductDemoService:
    service = ProductDemoService(runtime_mode="telemetry_replay")
    service._owner = _active_owner(alternatives_available=alternatives_available)
    service._bind_runtime_integrations()
    service.requests["RQ-TELEMETRY"] = ProductRequest("RQ-TELEMETRY", "Telemetry replay session")
    return service


def _event_file(
    path: Path,
    *,
    event_id: str,
    event_type: str,
    station_id: str = "station-a",
    charger_id: str = "A-01",
    source_timestamp: str = "2026-08-22T10:15:00+00:00",
    runtime_minute: int = 615,
) -> Path:
    path.write_text(
        json.dumps(
            {
                "event_id": event_id,
                "station_id": station_id,
                "charger_id": charger_id,
                "event_type": event_type,
                "source_timestamp": source_timestamp,
                "received_timestamp": "2026-08-22T10:16:00+00:00",
                "runtime_minute": runtime_minute,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def test_telemetry_fault_drives_product_reroute_and_explicit_acceptance(tmp_path: Path) -> None:
    service = _service()
    fault_path = _event_file(tmp_path / "fault.jsonl", event_id="fault-telemetry-1", event_type="FAULT_OBSERVED")

    outcomes = service.replay_telemetry(str(fault_path))
    snapshot = service.snapshot()
    source = next(station for station in snapshot["stations"] if station["id"] == "station-a")
    request = snapshot["request"]

    assert outcomes[0]["result"] == "APPLIED"
    assert source["chargers"][0]["status"] == "FAULTED"
    assert source["affected_work"][0]["remaining_energy_kwh"] == 20.0
    assert request["status"] == "RECOVERY_REQUIRED"
    assert request["current_operational_state"]["service_status"] == "DISRUPTED"
    assert service.requests["RQ-TELEMETRY"].reroute_offers.evaluation_request.required_energy_kwh == 20.0
    assert {offer["station_id"] for offer in snapshot["offers"]} == {"station-b", "station-c"}
    assert all(offer["station_id"] != "station-a" for offer in snapshot["offers"])
    assert {item["type"] for item in snapshot["notifications"]} >= {"CHARGER_FAULT", "VERIFIED_ALTERNATIVE"}

    chosen = snapshot["offers"][0]["station_id"]
    accepted = service.accept("RQ-TELEMETRY", f"Accept {chosen}")

    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert accepted["outcome"]["proposal"]["non_binding"] is True
    assert accepted["outcome"]["proposal"]["station_id"] == chosen


def test_duplicate_and_stale_telemetry_do_not_repeat_product_workflow(tmp_path: Path) -> None:
    service = _service()
    fault_path = _event_file(tmp_path / "fault.jsonl", event_id="fault-telemetry-dedup", event_type="FAULT_OBSERVED")

    assert service.replay_telemetry(str(fault_path))[0]["result"] == "APPLIED"
    before = service.snapshot()
    assert service.replay_telemetry(str(fault_path))[0]["result"] == "DUPLICATE"
    duplicate = service.snapshot()

    assert duplicate["events"] == before["events"]
    assert duplicate["notifications"] == before["notifications"]
    assert duplicate["offers"] == before["offers"]

    stale_path = _event_file(
        tmp_path / "stale.jsonl",
        event_id="fault-telemetry-stale",
        event_type="FAULT_OBSERVED",
        source_timestamp="2026-08-22T10:14:00+00:00",
        runtime_minute=615,
    )
    assert service.replay_telemetry(str(stale_path))[0]["result"] == "STALE"
    stale = service.snapshot()
    assert stale["events"] == before["events"]
    assert stale["notifications"] == before["notifications"]
    assert stale["offers"] == before["offers"]


def test_idle_fault_updates_product_without_fake_reroute(tmp_path: Path) -> None:
    service = ProductDemoService(runtime_mode="telemetry_replay")
    fault_path = _event_file(tmp_path / "idle-fault.jsonl", event_id="idle-fault", event_type="FAULT_OBSERVED")

    service.replay_telemetry(str(fault_path))
    snapshot = service.snapshot()

    station = next(item for item in snapshot["stations"] if item["id"] == "station-a")
    assert station["chargers"][0]["status"] == "FAULTED"
    assert station["affected_work"] == []
    assert snapshot["offers"] == []
    assert not any(event["type"] == "DISRUPTED" for event in snapshot["events"])
    assert {item["type"] for item in snapshot["notifications"]} == {"CHARGER_FAULT"}


def test_no_feasible_alternative_remains_a_typed_visible_disruption(tmp_path: Path) -> None:
    service = _service(alternatives_available=False)
    fault_path = _event_file(tmp_path / "fault.jsonl", event_id="fault-no-alternative", event_type="FAULT_OBSERVED")

    service.replay_telemetry(str(fault_path))
    snapshot = service.snapshot()

    assert snapshot["request"]["status"] == "NO_VERIFIED_ALTERNATIVE"
    assert snapshot["offers"] == []
    assert any(event["type"] == "NO_VERIFIED_ALTERNATIVE" for event in snapshot["events"])
    assert {item["type"] for item in snapshot["notifications"]} >= {
        "CHARGER_FAULT",
        "NO_VERIFIED_ALTERNATIVE",
    }


def test_telemetry_recovery_updates_state_without_auto_reassignment(tmp_path: Path) -> None:
    service = _service()
    fault_path = _event_file(tmp_path / "fault.jsonl", event_id="fault-before-recovery", event_type="FAULT_OBSERVED")
    recovery_path = _event_file(
        tmp_path / "recovery.jsonl",
        event_id="recovery-telemetry-1",
        event_type="RECOVERY_OBSERVED",
        source_timestamp="2026-08-22T10:20:00+00:00",
        runtime_minute=620,
    )

    service.replay_telemetry(str(fault_path))
    offers_before = service.snapshot()["offers"]
    result = service.replay_telemetry(str(recovery_path))
    snapshot = service.snapshot()

    station = next(item for item in snapshot["stations"] if item["id"] == "station-a")
    assert result[0]["result"] == "APPLIED"
    assert station["chargers"][0]["status"] == "AVAILABLE"
    assert station["sessions"][0]["phase"] == "CONNECTED_CHARGING"
    assert offers_before
    assert snapshot["offers"] == []
    assert snapshot["request"]["status"] == "STATE_CHANGED"
    assert snapshot["request"]["accepted_station_id"] is None
    assert snapshot["request"]["proposal"] is None
    assert any(item["type"] == "CHARGER_RECOVERY" for item in snapshot["notifications"])
    assert not any(event["type"] == "ACTION_PROPOSAL_READY" for event in snapshot["events"])


def test_telemetry_state_change_invalidates_reroute_offer_before_acceptance(tmp_path: Path) -> None:
    service = _service()
    fault_path = _event_file(tmp_path / "source-fault.jsonl", event_id="source-fault", event_type="FAULT_OBSERVED")
    service.replay_telemetry(str(fault_path))
    selected = service.snapshot()["offers"][0]["station_id"]
    charger_id = {"station-b": "B-01", "station-c": "C-02"}[selected]
    target_fault_path = _event_file(
        tmp_path / "target-fault.jsonl",
        event_id="target-fault",
        event_type="FAULT_OBSERVED",
        station_id=selected,
        charger_id=charger_id,
        source_timestamp="2026-08-22T10:16:00+00:00",
        runtime_minute=615,
    )
    service.replay_telemetry(str(target_fault_path))
    snapshot = service.snapshot()

    accepted = service.accept("RQ-TELEMETRY", f"Accept {selected}")

    assert snapshot["offers"] == []
    assert snapshot["request"]["status"] == "STATE_CHANGED"
    assert accepted["outcome"]["kind"] == "CLARIFICATION_REQUIRED"
    assert accepted["outcome"]["proposal"] is None
    assert accepted["outcome"]["recovery_offers"] == []

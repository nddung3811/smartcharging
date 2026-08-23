import pytest
from fastapi.testclient import TestClient

import src.api.routes.product as product_routes
import src.product.demo as product_demo
from src.data_pipeline.geocoding import GeocodedLocation
from src.data_pipeline.routing import RoadRoute
from src.product.demo import ProductDemoService
from src.product.main import app


@pytest.fixture(autouse=True)
def deterministic_product_service(monkeypatch: pytest.MonkeyPatch) -> None:
    service = ProductDemoService()
    service._recommender = service._deterministic_recommender
    monkeypatch.setattr(product_routes, "service", service)


def _client() -> TestClient:
    return TestClient(app)


def _create_current_proposal(client: TestClient, request_id: str = "RQ-1042") -> tuple[dict, dict]:
    recommendation = client.post(
        "/api/product/driver/chat",
        json={
            "request_id": request_id,
            "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2.",
        },
    ).json()
    acceptance = client.post(
        f"/api/product/driver/requests/{request_id}/accept",
        json={"utterance": "Accept station-c"},
    ).json()
    return recommendation, acceptance


def test_normal_driver_chat_and_acceptance_create_only_action_proposal() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "reset"})
    response = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2."},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "VERIFIED_FEASIBLE"
    assert body["offers"][0]["station_id"] == "station-b"
    assert body["offers"][0]["economic"]["ranking_applied"] is True
    assert body["offers"][0]["recommendation_label"] == "Tiết kiệm nhất"

    accepted = client.post("/api/product/driver/requests/RQ-1042/accept", json={"utterance": "Accept station-c"}).json()
    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert accepted["outcome"]["proposal"]["non_binding"] is True
    assert "reservation" not in accepted["request"]["status"].lower()


def test_fresh_product_recommendation_invokes_network_recommender_once() -> None:
    service = ProductDemoService()
    original = service._deterministic_recommender
    calls = 0

    def counting_recommender(*args: object) -> object:
        nonlocal calls
        calls += 1
        return original(*args)  # type: ignore[arg-type]

    service._recommender = counting_recommender  # type: ignore[assignment]
    body = service.recommend("RQ-ONE-SOLVE", "I need 20 kWh before 18:00 and prefer Station C, CCS2.")

    assert calls == 1
    assert [offer["station_id"] for offer in body["offers"]] == ["station-b", "station-c", "station-a"]


def test_current_proposal_is_bound_to_current_request_offer_and_source_version() -> None:
    client = _client()
    recommendation, acceptance = _create_current_proposal(client)

    selected_offer = next(offer for offer in recommendation["offers"] if offer["station_id"] == "station-c")
    request = acceptance["request"]
    proposal = request["proposal"]
    working_state = product_routes.service.requests["RQ-1042"].working_state

    assert request["accepted_station_id"] == "station-c"
    assert request["status"] == "ACTION_PROPOSAL_READY"
    assert proposal["request_id"] == request["request_id"]
    assert proposal["station_id"] == request["accepted_station_id"]
    assert proposal["source_version"] == selected_offer["source_version"]
    assert working_state is not None
    assert working_state.latest_action_proposal == product_routes.service.requests["RQ-1042"].proposal


def test_new_safe_failure_clears_old_current_artifacts() -> None:
    client = _client()
    recommendation, acceptance = _create_current_proposal(client)
    old_offer_ids = {offer["offer_id"] for offer in recommendation["offers"]}
    old_proposal = acceptance["request"]["proposal"]
    old_accepted_station = acceptance["request"]["accepted_station_id"]

    def failing_recommender(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("deterministic recommendation failure")

    product_routes.service._recommender = failing_recommender
    failed = client.post(
        "/api/product/driver/chat",
        json={
            "request_id": "RQ-1042",
            "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2.",
        },
    ).json()

    request = failed["request"]
    assert request["status"] == "SAFE_FAILURE"
    assert failed["offers"] == []
    assert request["current_verified_alternatives"] == []
    assert request["proposal"] is None
    assert request["proposal"] != old_proposal
    assert request["accepted_station_id"] is None
    assert request["accepted_station_id"] != old_accepted_station
    assert old_offer_ids.isdisjoint(offer["offer_id"] for offer in failed["offers"])


def test_new_clarification_clears_old_current_artifacts() -> None:
    client = _client()
    recommendation, acceptance = _create_current_proposal(client)
    old_offer_ids = {offer["offer_id"] for offer in recommendation["offers"]}
    old_proposal = acceptance["request"]["proposal"]

    clarification = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "hello"},
    ).json()

    request = clarification["request"]
    assert request["status"] == "CLARIFICATION_REQUIRED"
    assert clarification["clarification"]
    assert clarification["offers"] == []
    assert request["current_verified_alternatives"] == []
    assert request["accepted_station_id"] is None
    assert request["proposal"] is None
    assert request["proposal"] != old_proposal
    assert old_offer_ids.isdisjoint(offer["offer_id"] for offer in clarification["offers"])


def test_new_successful_recommendation_replaces_old_acceptance_context() -> None:
    client = _client()
    _, acceptance = _create_current_proposal(client)
    old_proposal = acceptance["request"]["proposal"]

    current = client.post(
        "/api/product/driver/chat",
        json={
            "request_id": "RQ-1042",
            "utterance": "I need 20 kWh before 18:00, CCS2, only Station A.",
        },
    ).json()

    request = current["request"]
    working_state = product_routes.service.requests["RQ-1042"].working_state
    assert request["status"] == "OPTIONS_AVAILABLE"
    assert {offer["station_id"] for offer in current["offers"]} == {"station-a"}
    assert request["current_verified_alternatives"] == current["offers"]
    assert request["accepted_station_id"] is None
    assert request["proposal"] is None
    assert request["proposal"] != old_proposal
    assert working_state is not None
    assert working_state.latest_action_proposal is None
    assert {offer["source_version"] for offer in current["offers"]} == {
        offer.source_sequence_or_version for offer in working_state.pending_offers
    }


def test_reset_clears_all_request_specific_current_artifacts() -> None:
    client = _client()
    _create_current_proposal(client)
    fault = client.post("/api/product/demo/control", json={"action": "fault"}).json()
    assert fault["notifications"]
    assert fault["offers"]

    reset = client.post("/api/product/demo/control", json={"action": "reset"}).json()

    assert reset["mode"] == "normal"
    assert reset["request"] is None
    assert reset["offers"] == []
    assert reset["notifications"] == []
    assert not any(event["type"] in {"CHARGER_FAULTED", "DISRUPTED", "VERIFIED_ALTERNATIVE"} for event in reset["events"])
    assert product_routes.service.requests == {}


def test_fault_invalidation_clears_old_accepted_station_with_old_proposal() -> None:
    client = _client()
    _, acceptance = _create_current_proposal(client)
    assert acceptance["request"]["accepted_station_id"] == "station-c"

    fault = client.post("/api/product/demo/control", json={"action": "fault"}).json()

    assert fault["request"]["status"] == "RECOVERY_REQUIRED"
    assert fault["request"]["proposal"] is None
    assert fault["request"]["accepted_station_id"] is None


def test_fault_makes_old_acceptance_stale_and_requires_fresh_alternative() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "reset"})
    client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2."},
    )
    client.post("/api/product/demo/control", json={"action": "fault"})
    result = client.post("/api/product/driver/requests/RQ-1042/accept", json={"utterance": "Accept station-c"}).json()
    assert result["outcome"]["kind"] == "CLARIFICATION_REQUIRED"
    assert result["outcome"]["proposal"] is None
    snapshot = client.get("/api/product/snapshot").json()
    assert {offer["station_id"] for offer in snapshot["offers"]} == {"station-a", "station-b"}


def test_fault_demo_exposes_alternative_then_fresh_acceptance_creates_new_proposal() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "reset"})
    client.post(
        "/api/product/driver/chat",
        json={
            "request_id": "RQ-1042",
            "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2.",
        },
    )
    fault = client.post("/api/product/demo/control", json={"action": "fault"}).json()
    assert fault["request"]["status"] == "RECOVERY_REQUIRED"
    assert {offer["station_id"] for offer in fault["offers"]} == {"station-a", "station-b"}
    accepted = client.post("/api/product/driver/requests/RQ-1042/accept", json={"utterance": "Accept station-b"}).json()
    assert accepted["outcome"]["kind"] == "ACTION_PROPOSAL_CREATED"
    assert accepted["outcome"]["proposal"]["station_id"] == "station-b"


def test_product_read_model_exposes_station_power_offer_timing_and_authorities() -> None:
    client = _client()
    snapshot = client.get("/api/product/snapshot").json()
    station = next(item for item in snapshot["stations"] if item["id"] == "station-c")
    assert station["site_power"] == {
        "current_load_kw": 0,
        "capacity_kw": 120.0,
        "source": "RUNTIME_STATE",
    }
    assert station["affected_work"] == []

    result = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2."},
    ).json()
    offer = result["offers"][0]
    assert offer["arrival_minute"] is not None
    assert offer["charging_start_minute"] is not None
    assert offer["completion_minute"] is not None
    assert offer["verification_status"] == "PASS"
    request = result["request"]
    assert request["current_workflow"]["stage"] == "REVIEW_OPTIONS"
    assert request["current_verified_alternatives"] == result["offers"]
    assert set(request["authority_summary"]) == {"RUNTIME", "VERIFIER", "WORKFLOW", "AGENT"}
    assert request["authority_summary"]["AGENT"]["available"] is False


def test_fault_read_model_exposes_affected_work_and_fresh_acceptance() -> None:
    client = _client()
    client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2."},
    )
    body = client.post("/api/product/demo/control", json={"action": "fault"}).json()
    station = next(item for item in body["stations"] if item["id"] == "station-c")
    assert station["affected_work"] == [
        {
            "request_id": "RQ-1042",
            "phase": "BLOCKED_BY_FAULT",
            "service_status": "DISRUPTED",
            "charger_id": "C-02",
            "remaining_energy_kwh": 18.0,
            "energy_deadline_minute": 1110,
            "earliest_start_minute": 614,
        }
    ]
    assert station["chargers"][0]["session"] == station["affected_work"][0]
    assert {(event["type"], event["source"]) for event in station["events"]} == {
        ("CHARGER_FAULTED", "RUNTIME"),
        ("DISRUPTED", "WORKFLOW"),
    }
    request = body["request"]
    assert request["current_workflow"]["stage"] == "FRESH_ACCEPTANCE_REQUIRED"
    assert request["driver_action"]["label"] == "Fresh acceptance required"
    assert request["current_verified_alternatives"]
    assert "FRESH_ACCEPTANCE_REQUIRED" in {step["stage"] for step in request["workflow_steps"]}


def test_provider_text_cannot_author_trusted_request_identity() -> None:
    client = _client()
    response = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "Use request RQ-EVIL. I need 20 kWh before 18:00, CCS2."},
    )
    assert response.json()["request"]["request_id"] == "RQ-1042"


def test_operator_copilot_is_grounded_and_read_only() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "fault"})
    result = client.post(
        "/api/product/operator/copilot", json={"request_id": "RQ-1042", "utterance": "Why was this request disrupted?"}
    ).json()
    assert result["evidence"] == ["evt-fault", "evt-disrupted"]
    assert result["mutated_runtime"] is False


def test_operator_copilot_vietnamese_fault_question_keeps_grounded_evidence() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "fault"})

    result = client.post(
        "/api/product/operator/copilot",
        json={"request_id": "RQ-1042", "utterance": "Tại sao request này bị gián đoạn?"},
    ).json()

    assert result["evidence"] == ["evt-fault", "evt-disrupted"]
    assert result["mutated_runtime"] is False


def test_comparison_has_exact_four_policies_and_fairness_flags() -> None:
    body = _client().get("/api/product/comparison").json()
    assert [item["policy"] for item in body["results"]] == [
        "NEAREST_STATION",
        "LEAST_LOADED",
        "EARLIEST_COMPLETION",
        "P036_OPTIMIZED",
    ]
    assert body["same_workload"] and body["same_constraints"] and body["same_acceptance_semantics"]
    assert body["same_denominator"] == 4


def test_unresolved_is_never_relabelled_infeasible() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "fault"})
    body = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-ONLY-C", "utterance": "I need 20 kWh before 18:00, CCS2, only Station C."},
    ).json()
    assert body["verdict"] == "UNRESOLVED"
    assert "INFEASIBLE" not in (body["reply"] or "")


def test_frontend_has_no_false_authority_claims() -> None:
    from pathlib import Path

    frontend = Path(__file__).resolve().parents[2] / "frontend"
    source_files = [
        path for path in frontend.rglob("*.js") if ".next" not in path.parts and "node_modules" not in path.parts
    ]
    text = "\n".join(path.read_text(encoding="utf-8") for path in source_files)
    for forbidden in (
        "Reservation confirmed",
        "Booking confirmed",
        "Session committed",
        "Vehicle moved",
        "Vehicle relocated",
        "Rerouted successfully",
        "Charger secured",
        "Slot guaranteed",
    ):
        assert forbidden not in text


def test_frontend_binds_product_ui_compliance_fields() -> None:
    from pathlib import Path

    frontend = Path(__file__).resolve().parents[2] / "frontend"
    station_page = (frontend / "app/operator/stations/[stationId]/page.js").read_text(encoding="utf-8")
    operator_page = (frontend / "app/operator/page.js").read_text(encoding="utf-8")
    simulation_page = (frontend / "app/operator/simulation/page.js").read_text(encoding="utf-8")
    request_page = (frontend / "app/operator/requests/[requestId]/page.js").read_text(encoding="utf-8")
    driver_page = (frontend / "app/driver/page.js").read_text(encoding="utf-8")

    for field in ("connector_types", "site_power_kw", "provenance", "snapshot_version"):
        assert field in station_page
    assert "Chưa kết nối telemetry" in station_page
    assert 'redirect("/operator/requests")' in operator_page
    assert "OperatorWorkspace" in simulation_page
    for field in (
        "current_workflow",
        "driver_action",
        "workflow_steps",
        "current_operational_state",
        "current_verified_alternatives",
        "authority_summary",
    ):
        assert field in request_page
    for authority in ("RUNTIME", "VERIFIER", "WORKFLOW", "AGENT"):
        assert authority in request_page
    for label in ("Travel", "Estimated arrival", "Charging start", "Estimated completion"):
        assert label in driver_page
    assert "workflow_steps" in driver_page
    assert "non-binding" in driver_page


def test_actual_m3_to_m4_product_path_is_coherent(monkeypatch: pytest.MonkeyPatch) -> None:
    service = ProductDemoService()
    canonical_slices: dict[str, tuple[tuple[int, int, float], ...]] = {}
    original_evaluator = product_demo.evaluate_operating_cost

    def capture_canonical_slices(slices: object, **kwargs: object) -> object:
        exact_slices = tuple(slices)  # type: ignore[arg-type]
        canonical_slices[exact_slices[0].station_id] = tuple(
            (item.start_minute, item.end_minute, item.allocated_power_kw) for item in exact_slices
        )
        return original_evaluator(exact_slices, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(product_demo, "evaluate_operating_cost", capture_canonical_slices)
    body = service.recommend("RQ-M3", "I need 20 kWh before 18:00 and prefer Station C, CCS2.")
    assert body["verdict"] == "VERIFIED_FEASIBLE"
    assert [offer["station_id"] for offer in body["offers"]] == ["station-b", "station-c", "station-a"]
    assert all(offer["status"] == "VERIFIED_FEASIBLE" for offer in body["offers"])
    assert body["offers"][0]["economic"] == {
        "availability": "EVALUATED",
        "estimated_procurement_cost": "56000.000",
        "currency": "VND",
        "provenance": "PURE_SYNTHETIC",
        "tariff_provenance": "P036_SIMULATED",
        "tariff_profile_id": "vn-demo-tou-economy",
        "tariff_dataset_version": "p036-demo-v1",
        "tariff_profile_version": "p036-demo-v1",
        "tariff_period_at_start": "PEAK",
        "proof_state": "EVIDENCE_ONLY",
        "reason": None,
        "ranking_applied": True,
        "economic_rank": 1,
    }
    assert body["offers"][1]["station_id"] == "station-c"
    assert body["offers"][1]["preference"] == "PREFERRED"
    assert body["offers"][1]["economic"]["estimated_procurement_cost"] == "64000.000"
    assert body["offers"][2]["economic"]["estimated_procurement_cost"] == "72000.000"
    assert set(canonical_slices) == {"station-a", "station-b", "station-c"}
    for offer in body["offers"]:
        slices = canonical_slices[offer["station_id"]]
        assert slices == tuple(sorted(slices))
        assert all(0 <= start < end <= 1080 and power > 0 for start, end, power in slices)
        delivered = 0.0
        derived_completion = None
        for start, end, power in slices:
            delivered += power * (end - start) / 60
            if derived_completion is None and delivered >= 20.0 - 1e-6:
                derived_completion = end
        assert delivered == pytest.approx(20.0, abs=1e-6)
        assert offer["completion_minute"] == derived_completion


@pytest.mark.parametrize("utterance", ["hello", "reserve whatever"])
def test_unsupported_deterministic_grounding_requires_clarification(utterance: str) -> None:
    body = (
        _client()
        .post(
            "/api/product/driver/chat",
            json={"request_id": "RQ-UNSUPPORTED", "utterance": utterance},
        )
        .json()
    )
    assert body["request"]["status"] == "CLARIFICATION_REQUIRED"
    assert body["offers"] == []
    assert body["verdict"] is None
    assert body["clarification"]


def test_unsupported_input_cannot_later_create_action_proposal() -> None:
    client = _client()
    client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-UNSUPPORTED", "utterance": "hello"},
    )
    accepted = client.post(
        "/api/product/driver/requests/RQ-UNSUPPORTED/accept",
        json={"utterance": "Accept station-c"},
    ).json()
    assert accepted["outcome"]["kind"] == "CLARIFICATION_REQUIRED"
    assert accepted["outcome"]["proposal"] is None


def test_valid_deterministic_charging_request_still_works() -> None:
    body = (
        _client()
        .post(
            "/api/product/driver/chat",
            json={
                "request_id": "RQ-VALID",
                "utterance": "I need 20 kWh before 6 PM and prefer Station C.",
            },
        )
        .json()
    )
    assert body["verdict"] == "VERIFIED_FEASIBLE"
    assert body["offers"][0]["station_id"] == "station-b"
    assert body["offers"][0]["economic"]["estimated_procurement_cost"] == "56000.000"
    assert any(
        offer["station_id"] == "station-c" and offer["status"] == "VERIFIED_FEASIBLE" for offer in body["offers"]
    )


def test_driver_chat_remembers_vehicle_soc_and_completes_request_on_a_later_turn() -> None:
    client = _client()
    first = client.post(
        "/api/product/driver/chat",
        json={
            "request_id": "RQ-MULTI-TURN",
            "utterance": "Xe của tôi là VF 8 Plus, pin hiện tại 15%, tôi muốn sạc lên 80%.",
        },
    ).json()

    assert first["request"]["status"] == "CLARIFICATION_REQUIRED"
    assert first["clarification_fields"] == ["energy_deadline_minute"]
    assert [item["role"] for item in first["request"]["conversation"]] == ["driver", "assistant"]

    second = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-MULTI-TURN", "utterance": "Tôi cần sạc xong trước 18:00."},
    ).json()

    assert second["request"]["status"] == "OPTIONS_AVAILABLE"
    assert second["verdict"] == "VERIFIED_FEASIBLE"
    assert second["request"]["canonical_request"]["required_energy_kwh"] == pytest.approx(57.005)
    assert second["request"]["canonical_request"]["max_charge_power_kw"] == pytest.approx(149.0)
    assert second["request"]["canonical_request"]["connector_type"] == "CCS2"
    assert [item["role"] for item in second["request"]["conversation"]] == [
        "driver",
        "assistant",
        "driver",
        "assistant",
    ]


def test_natural_driver_chat_geocodes_address_before_location_recommendation() -> None:
    class Geocoder:
        def geocode(self, query: str) -> GeocodedLocation:
            assert query == "43 Lương Khánh Thiện, Hà Nội"
            return GeocodedLocation(20.997, 105.848, query, "TEST_GEOCODER")

    class Router:
        def route_table(self, latitude, longitude, destinations):
            assert (latitude, longitude) == (20.997, 105.848)
            return tuple(
                RoadRoute(station_id, float(index + 1), index + 3, "TEST_ROUTE")
                for index, (station_id, _, _) in enumerate(destinations)
            )

    service = ProductDemoService(geocoding_provider=Geocoder(), routing_provider=Router())
    service._recommender = service._deterministic_recommender
    body = service.recommend(
        "RQ-NATURAL-LOCATION",
        "Xe của tôi là VF 8 Plus, pin hiện tại 15%, muốn sạc lên 80% trước 18:00, "
        "vị trí của tôi đang đứng là 43 Lương Khánh Thiện, Hà Nội.",
    )

    assert body["verdict"] == "VERIFIED_FEASIBLE"
    assert body["driver_location"] == {"latitude": 20.997, "longitude": 105.848}
    assert body["request"]["canonical_request"]["origin_id"] == "driver-location"
    assert body["request"]["canonical_request"]["required_energy_kwh"] == pytest.approx(57.005)
    assert body["candidates"]


def test_copilot_after_reset_has_no_false_disruption_or_alternative_evidence() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "reset"})
    disrupted = client.post(
        "/api/product/operator/copilot",
        json={"request_id": "RQ-1042", "utterance": "Why was RQ-1042 disrupted?"},
    ).json()
    alternative = client.post(
        "/api/product/operator/copilot",
        json={"request_id": "RQ-1042", "utterance": "What is the latest verified alternative?"},
    ).json()
    assert disrupted["evidence"] == []
    assert "no current trusted" in disrupted["answer"].lower()
    assert alternative["evidence"] == []
    assert "no current verified alternative" in alternative["answer"].lower()


def test_copilot_uses_current_fault_and_verified_alternative_evidence() -> None:
    client = _client()
    client.post(
        "/api/product/driver/chat",
        json={
            "request_id": "RQ-1042",
            "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2.",
        },
    )
    client.post("/api/product/demo/control", json={"action": "fault"})
    disrupted = client.post(
        "/api/product/operator/copilot",
        json={"request_id": "RQ-1042", "utterance": "Why was RQ-1042 disrupted?"},
    ).json()
    alternative = client.post(
        "/api/product/operator/copilot",
        json={"request_id": "RQ-1042", "utterance": "What is the latest verified alternative?"},
    ).json()
    assert disrupted["evidence"] == ["evt-fault", "evt-disrupted"]
    assert set(alternative["evidence"]) == {
        "station-a:minute-615|station-a:1,station-b:1,station-c:2",
        "station-b:minute-615|station-a:1,station-b:1,station-c:2",
    }
    assert "station-a" in alternative["answer"] and "station-b" in alternative["answer"]
    assert alternative["mutated_runtime"] is False


def test_explanation_is_bound_to_current_offer_set() -> None:
    client = _client()
    client.post(
        "/api/product/driver/chat",
        json={
            "request_id": "RQ-1042",
            "utterance": "I need 20 kWh before 18:00 and prefer Station C, CCS2.",
        },
    )
    normal = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "Why station-c?"},
    ).json()
    assert "station-c" in normal["reply"]

    client.post("/api/product/demo/control", json={"action": "fault"})
    ambiguous = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "Why this station?"},
    ).json()
    assert ambiguous["reply"] is None
    assert ambiguous["clarification"]

    current = client.post(
        "/api/product/driver/chat",
        json={"request_id": "RQ-1042", "utterance": "Why station-a?"},
    ).json()
    assert "station-a" in current["reply"]
    assert "station-c" not in current["reply"]
    assert "C-02" not in current["reply"]


def test_repeated_fault_is_idempotent_and_reset_restores_repeatability() -> None:
    client = _client()
    client.post("/api/product/demo/control", json={"action": "reset"})
    first = client.post("/api/product/demo/control", json={"action": "fault"})
    second = client.post("/api/product/demo/control", json={"action": "fault"})
    assert first.status_code == second.status_code == 200
    assert second.json() == first.json()
    assert [event["id"] for event in second.json()["events"]].count("evt-fault") == 1

    reset = client.post("/api/product/demo/control", json={"action": "reset"}).json()
    assert reset["mode"] == "normal"
    assert all(station["health"] == "HEALTHY" for station in reset["stations"])
    reapplied = client.post("/api/product/demo/control", json={"action": "fault"})
    assert reapplied.status_code == 200
    assert reapplied.json()["mode"] == "fault"


@pytest.mark.parametrize("action", ["faulty", "resetx", "", "FAULT"])
def test_demo_control_accepts_only_exact_supported_actions(action: str) -> None:
    response = _client().post("/api/product/demo/control", json={"action": action})
    assert response.status_code == 422

import json
from copy import deepcopy

import pytest
from httpx import ASGITransport, AsyncClient

from src.api.errors import INTERNAL_ERROR_MESSAGE, INTERNAL_INVARIANT_MESSAGE, INVALID_INPUT_MESSAGE
from src.application.errors import ApplicationInvariantError
from src.domain import Charger, ConnectorType, EVRequest, NetworkState, Station, TravelTimeMatrix
from src.main import app
from src.recommendation import BaselinePolicy, recommend_top_k

pytestmark = pytest.mark.asyncio


def _payload(*, policy: str = "NEAREST_STATION", k: int = 2) -> dict[str, object]:
    return {
        "network_snapshot": {
            "current_minute": 0,
            "stations": [
                {
                    "id": "station-a",
                    "site_power_cap_kw": 100.0,
                    "chargers": [
                        {"id": "charger-a", "connector_type": "CCS2", "max_power_kw": 50.0, "status": "AVAILABLE"}
                    ],
                },
                {
                    "id": "station-b",
                    "site_power_cap_kw": 100.0,
                    "chargers": [
                        {"id": "charger-b", "connector_type": "CCS2", "max_power_kw": 50.0, "status": "AVAILABLE"}
                    ],
                },
            ],
            "committed_plans": [],
        },
        "request": {
            "id": "request-a",
            "origin_id": "origin-a",
            "required_connector_type": "CCS2",
            "required_energy_kwh": 10.0,
            "max_charge_power_kw": 50.0,
            "arrival_minute": 0,
            "deadline_minute": 60,
            "max_wait_minutes": 30,
        },
        "travel_times": {"origin-a": {"station-a": 0, "station-b": 5}},
        "policy": policy,
        "k": k,
    }


def _direct_options():
    stations = (
        Station("station-a", 100.0, [Charger("charger-a", ConnectorType.CCS2, 50.0)]),
        Station("station-b", 100.0, [Charger("charger-b", ConnectorType.CCS2, 50.0)]),
    )
    return recommend_top_k(
        NetworkState({station.id: station for station in stations}, 0),
        EVRequest("request-a", "origin-a", ConnectorType.CCS2, 10.0, 50.0, 0, 60, 30),
        TravelTimeMatrix({"origin-a": {"station-a": 0, "station-b": 5}}),
        BaselinePolicy.NEAREST_STATION,
        2,
    )


@pytest.mark.parametrize(
    ("policy", "reason"),
    [
        ("NEAREST_STATION", "TRAVEL_TIME"),
        ("LEAST_LOADED", "CURRENT_LOAD"),
        ("EARLIEST_COMPLETION", "ESTIMATED_COMPLETION"),
    ],
)
async def test_all_policies_return_ranked_recommendations(client, policy: str, reason: str) -> None:
    response = await client.post("/api/v1/recommendations", json=_payload(policy=policy))

    assert response.status_code == 200
    assert [option["recommendation"]["rank"] for option in response.json()["options"]] == [1, 2]
    assert all(option["recommendation"]["reason_codes"] == [reason] for option in response.json()["options"])


async def test_response_matches_direct_m1_field_by_field_without_reranking(client) -> None:
    response = await client.post("/api/v1/recommendations", json=_payload())

    assert response.status_code == 200
    expected = {
        "options": [
            {
                "recommendation": {
                    "request_id": option.recommendation.request_id,
                    "station_id": option.recommendation.station_id,
                    "rank": option.recommendation.rank,
                    "estimated_travel_minutes": option.recommendation.estimated_travel_minutes,
                    "estimated_wait_minutes": option.recommendation.estimated_wait_minutes,
                    "estimated_charge_minutes": option.recommendation.estimated_charge_minutes,
                    "estimated_finish_minute": option.recommendation.estimated_finish_minute,
                    "is_feasible": option.recommendation.is_feasible,
                    "reason_codes": [code.value for code in option.recommendation.reason_codes],
                },
                "candidate_allocation": {
                    "request_id": option.candidate_plan.request_id,
                    "station_id": option.candidate_plan.station_id,
                    "charger_id": option.candidate_plan.charger_id,
                    "start_minute": option.candidate_plan.start_minute,
                    "end_minute": option.candidate_plan.end_minute,
                    "allocated_power_kw": option.candidate_plan.allocated_power_kw,
                },
            }
            for option in _direct_options()
        ]
    }
    assert response.json() == expected


async def test_top_k_fewer_than_k_and_repeated_requests_are_deterministic(client) -> None:
    request = _payload(k=1)
    before = deepcopy(request)
    first = await client.post("/api/v1/recommendations", json=request)
    second = await client.post("/api/v1/recommendations", json=request)
    all_options = await client.post("/api/v1/recommendations", json=_payload(k=5))

    assert len(first.json()["options"]) == 1
    assert first.json() == second.json()
    assert len(all_options.json()["options"]) == 2
    assert request == before


async def test_response_contains_exact_nested_allocation_without_history_fields(client) -> None:
    response = await client.post("/api/v1/recommendations", json=_payload(k=1))

    assert response.status_code == 200
    option = response.json()["options"][0]
    assert set(option) == {"recommendation", "candidate_allocation"}
    assert "committed_plans" not in option
    assert "plan_history" not in option
    assert set(option["candidate_allocation"]) == {
        "request_id",
        "station_id",
        "charger_id",
        "start_minute",
        "end_minute",
        "allocated_power_kw",
    }


async def test_faulted_or_connector_mismatch_returns_exact_empty_options(client) -> None:
    faulted = _payload()
    faulted["network_snapshot"]["stations"][0]["chargers"][0]["status"] = "FAULTED"  # type: ignore[index]
    faulted["network_snapshot"]["stations"][1]["chargers"][0]["status"] = "FAULTED"  # type: ignore[index]
    mismatch = _payload()
    mismatch["request"]["required_connector_type"] = "CHADEMO"  # type: ignore[index]

    faulted_response = await client.post("/api/v1/recommendations", json=faulted)
    mismatch_response = await client.post("/api/v1/recommendations", json=mismatch)

    assert faulted_response.status_code == mismatch_response.status_code == 200
    assert faulted_response.json() == mismatch_response.json() == {"options": []}


async def test_current_plans_affect_occupancy_slot_and_half_open_adjacency(client) -> None:
    request = _payload(k=1)
    request["network_snapshot"]["stations"] = [request["network_snapshot"]["stations"][0]]  # type: ignore[index]
    request["travel_times"] = {"origin-a": {"station-a": 0}}
    request["network_snapshot"]["committed_plans"] = [  # type: ignore[index]
        {
            "request_id": "other",
            "station_id": "station-a",
            "charger_id": "charger-a",
            "start_minute": 0,
            "end_minute": 12,
            "allocated_power_kw": 20.0,
        }
    ]

    response = await client.post("/api/v1/recommendations", json=request)

    assert response.status_code == 200
    assert response.json()["options"][0]["candidate_allocation"]["start_minute"] == 12


async def test_current_minute_and_site_cap_conflict_affect_candidates(client) -> None:
    current = _payload(k=1)
    current["network_snapshot"]["current_minute"] = 10  # type: ignore[index]
    current["travel_times"] = {"origin-a": {"station-a": 0, "station-b": 100}}
    current_response = await client.post("/api/v1/recommendations", json=current)

    conflict = _payload(k=1)
    conflict["network_snapshot"]["stations"] = [
        {
            "id": "station-a",
            "site_power_cap_kw": 80.0,
            "chargers": [
                {"id": "charger-a", "connector_type": "CCS2", "max_power_kw": 50.0, "status": "AVAILABLE"},
                {"id": "charger-b", "connector_type": "CCS2", "max_power_kw": 50.0, "status": "AVAILABLE"},
            ],
        }
    ]
    conflict["travel_times"] = {"origin-a": {"station-a": 0}}
    conflict["network_snapshot"]["committed_plans"] = [  # type: ignore[index]
        {
            "request_id": "other",
            "station_id": "station-a",
            "charger_id": "charger-b",
            "start_minute": 0,
            "end_minute": 20,
            "allocated_power_kw": 40.0,
        }
    ]
    conflict_response = await client.post("/api/v1/recommendations", json=conflict)

    assert current_response.json()["options"][0]["candidate_allocation"]["start_minute"] == 10
    assert conflict_response.json()["options"][0]["candidate_allocation"]["start_minute"] == 20


async def test_committed_plan_load_and_deadline_wait_infeasibility(client) -> None:
    loaded = _payload(policy="LEAST_LOADED", k=2)
    loaded["network_snapshot"]["committed_plans"] = [  # type: ignore[index]
        {
            "request_id": "a-future",
            "station_id": "station-a",
            "charger_id": "charger-a",
            "start_minute": 20,
            "end_minute": 30,
            "allocated_power_kw": 20.0,
        }
    ]
    loaded_response = await client.post("/api/v1/recommendations", json=loaded)

    deadline = _payload(k=1)
    deadline["network_snapshot"]["stations"] = [deadline["network_snapshot"]["stations"][0]]  # type: ignore[index]
    deadline["travel_times"] = {"origin-a": {"station-a": 0}}
    deadline["network_snapshot"]["committed_plans"] = [  # type: ignore[index]
        {
            "request_id": "other",
            "station_id": "station-a",
            "charger_id": "charger-a",
            "start_minute": 0,
            "end_minute": 20,
            "allocated_power_kw": 20.0,
        }
    ]
    deadline["request"]["deadline_minute"] = 30  # type: ignore[index]
    deadline_response = await client.post("/api/v1/recommendations", json=deadline)
    deadline["request"]["deadline_minute"] = 60  # type: ignore[index]
    deadline["request"]["max_wait_minutes"] = 10  # type: ignore[index]
    wait_response = await client.post("/api/v1/recommendations", json=deadline)

    assert loaded_response.json()["options"][0]["recommendation"]["station_id"] == "station-b"
    assert deadline_response.json() == {"options": []}
    assert wait_response.json() == {"options": []}


async def test_least_loaded_equal_load_uses_station_id_tie_break(client) -> None:
    response = await client.post("/api/v1/recommendations", json=_payload(policy="LEAST_LOADED", k=2))

    assert response.status_code == 200
    options = response.json()["options"]
    assert [option["recommendation"]["station_id"] for option in options] == ["station-a", "station-b"]
    assert [option["recommendation"]["rank"] for option in options] == [1, 2]


async def test_unused_partial_origin_is_valid_and_source_payload_is_unchanged(client) -> None:
    request = _payload()
    request["travel_times"]["unused-origin"] = {"station-a": 2}  # type: ignore[index]
    before = deepcopy(request)

    response = await client.post("/api/v1/recommendations", json=request)

    assert response.status_code == 200
    assert request == before


@pytest.mark.parametrize(
    "mutate",
    [
        lambda request: request["network_snapshot"].__setitem__(
            "stations", request["network_snapshot"]["stations"] * 2
        ),
        lambda request: request["network_snapshot"]["stations"][0]["chargers"].append(
            request["network_snapshot"]["stations"][0]["chargers"][0]
        ),
        lambda request: request["network_snapshot"].__setitem__(
            "committed_plans",
            [
                {
                    "request_id": "other",
                    "station_id": "missing",
                    "charger_id": "charger",
                    "start_minute": 0,
                    "end_minute": 10,
                    "allocated_power_kw": 20.0,
                }
            ],
        ),
        lambda request: request["network_snapshot"].__setitem__(
            "committed_plans",
            [
                {
                    "request_id": "other",
                    "station_id": "station-a",
                    "charger_id": "missing",
                    "start_minute": 0,
                    "end_minute": 10,
                    "allocated_power_kw": 20.0,
                }
            ],
        ),
        lambda request: request["network_snapshot"].__setitem__(
            "committed_plans",
            [
                {
                    "request_id": "other",
                    "station_id": "station-a",
                    "charger_id": "charger-a",
                    "start_minute": 0,
                    "end_minute": 10,
                    "allocated_power_kw": 20.0,
                },
                {
                    "request_id": "other",
                    "station_id": "station-a",
                    "charger_id": "charger-a",
                    "start_minute": 10,
                    "end_minute": 20,
                    "allocated_power_kw": 20.0,
                },
            ],
        ),
        lambda request: request["network_snapshot"].__setitem__(
            "committed_plans",
            [
                {
                    "request_id": "other",
                    "station_id": "station-a",
                    "charger_id": "charger-a",
                    "start_minute": 0,
                    "end_minute": 10,
                    "allocated_power_kw": 20.0,
                },
                {
                    "request_id": "other",
                    "station_id": "station-a",
                    "charger_id": "charger-a",
                    "start_minute": 0,
                    "end_minute": 10,
                    "allocated_power_kw": 20.0,
                },
            ],
        ),
    ],
)
async def test_snapshot_integrity_errors_are_normalized_422(client, mutate) -> None:
    request = _payload()
    mutate(request)

    response = await client.post("/api/v1/recommendations", json=request)

    assert response.status_code == 422
    assert response.json() == {"error": {"code": "INVALID_INPUT", "message": INVALID_INPUT_MESSAGE}}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda request: request.__setitem__("extra", True),
        lambda request: request["network_snapshot"].__setitem__("extra", True),
        lambda request: request["network_snapshot"]["stations"][0].__setitem__("extra", True),
        lambda request: request["network_snapshot"]["stations"][0]["chargers"][0].__setitem__("extra", True),
        lambda request: request["request"].__setitem__("extra", True),
        lambda request: request.__setitem__("policy", "UNKNOWN"),
        lambda request: request.__setitem__("k", "1"),
        lambda request: request.__setitem__("k", 1.0),
        lambda request: request.__setitem__("k", True),
        lambda request: request.__setitem__("k", 0),
        lambda request: request["network_snapshot"].__setitem__("current_minute", -1),
        lambda request: request["request"].__setitem__("required_energy_kwh", "10.0"),
        lambda request: request["request"].__setitem__("required_energy_kwh", True),
        lambda request: request["network_snapshot"].__setitem__(
            "committed_plans",
            [
                {
                    "request_id": "other",
                    "station_id": "station-a",
                    "charger_id": "charger-a",
                    "start_minute": 10,
                    "end_minute": 10,
                    "allocated_power_kw": 20.0,
                }
            ],
        ),
        lambda request: request["network_snapshot"].__setitem__(
            "committed_plans",
            [
                {
                    "request_id": "other",
                    "station_id": "station-a",
                    "charger_id": "charger-a",
                    "start_minute": 0,
                    "end_minute": 10,
                    "allocated_power_kw": True,
                }
            ],
        ),
        lambda request: request["request"].__setitem__("required_energy_kwh", float("nan")),
        lambda request: request["request"].__setitem__("required_energy_kwh", float("inf")),
        lambda request: request["request"].__setitem__("required_energy_kwh", float("-inf")),
        lambda request: request["travel_times"]["origin-a"].__setitem__("station-a", float("nan")),
        lambda request: request["travel_times"]["origin-a"].__setitem__("station-a", float("inf")),
    ],
)
async def test_strict_dto_failures_are_normalized_422(client, mutate) -> None:
    request = _payload()
    mutate(request)

    response = await client.post(
        "/api/v1/recommendations",
        content=json.dumps(request, allow_nan=True),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json() == {"error": {"code": "INVALID_INPUT", "message": INVALID_INPUT_MESSAGE}}


async def test_missing_travel_origin_or_station_route_is_normalized_422(client) -> None:
    missing_origin = _payload()
    missing_origin["request"]["origin_id"] = "missing"  # type: ignore[index]
    missing_station = _payload()
    missing_station["travel_times"] = {"origin-a": {"station-a": 0}}

    first = await client.post("/api/v1/recommendations", json=missing_origin)
    second = await client.post("/api/v1/recommendations", json=missing_station)

    assert first.status_code == second.status_code == 422


async def test_same_charger_id_is_valid_across_stations(client) -> None:
    request = _payload()
    request["network_snapshot"]["stations"][1]["chargers"][0]["id"] = "charger-a"  # type: ignore[index]

    response = await client.post("/api/v1/recommendations", json=request)

    assert response.status_code == 200


async def test_safe_error_boundaries_and_router_regressions(client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.api.routes.recommendations.recommend_from_input",
        lambda _: (_ for _ in ()).throw(ApplicationInvariantError("private invariant")),
    )
    invariant = await client.post("/api/v1/recommendations", json=_payload())
    assert invariant.status_code == 500
    assert invariant.json() == {"error": {"code": "INTERNAL_INVARIANT_ERROR", "message": INTERNAL_INVARIANT_MESSAGE}}
    assert "private invariant" not in invariant.text

    monkeypatch.setattr(
        "src.api.routes.recommendations.recommend_from_input",
        lambda _: (_ for _ in ()).throw(TypeError("private unexpected")),
    )
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as safe_client:
        unexpected = await safe_client.post("/api/v1/recommendations", json=_payload())
    assert unexpected.status_code == 500
    assert unexpected.json() == {"error": {"code": "INTERNAL_ERROR", "message": INTERNAL_ERROR_MESSAGE}}
    assert "private unexpected" not in unexpected.text

    assert (await client.get("/health")).json() == {"status": "ok"}
    assert (await client.post("/api/v1/chat")).status_code == 404
    assert (await client.get("/api/v1/status")).status_code == 404


async def test_openapi_has_closed_dtos_and_dynamic_travel_mappings(client) -> None:
    schema = (await client.get("/openapi.json")).json()
    assert "/api/v1/recommendations" in schema["paths"]
    assert schema["components"]["schemas"]["RecommendationRequest"]["additionalProperties"] is False
    assert schema["components"]["schemas"]["NetworkSnapshotRequest"]["additionalProperties"] is False
    assert schema["components"]["schemas"]["CommittedPlanRequest"]["additionalProperties"] is False
    for schema_name in (
        "RecommendationStationRequest",
        "RecommendationChargerRequest",
        "RecommendationEVRequestRequest",
    ):
        assert schema["components"]["schemas"][schema_name]["additionalProperties"] is False
    travel_schema = schema["components"]["schemas"]["RecommendationRequest"]["properties"]["travel_times"]
    assert travel_schema["additionalProperties"]["additionalProperties"]["type"] == "integer"
    assert "CandidateAllocationResponse" in schema["components"]["schemas"]
    assert set(schema["components"]["schemas"]["RecommendationsResponse"]["properties"]) == {"options"}
    assert set(schema["components"]["schemas"]["RecommendationOptionResponse"]["properties"]) == {
        "recommendation",
        "candidate_allocation",
    }
    assert schema["components"]["schemas"]["RecommendationBaselinePolicyValue"]["enum"] == [
        "NEAREST_STATION",
        "LEAST_LOADED",
        "EARLIEST_COMPLETION",
    ]
    assert schema["components"]["schemas"]["RecommendationReasonCodeValue"]["enum"] == [
        "TRAVEL_TIME",
        "CURRENT_LOAD",
        "ESTIMATED_COMPLETION",
    ]
    assert "/api/v1/chat" not in schema["paths"]
    assert "/api/v1/status" not in schema["paths"]

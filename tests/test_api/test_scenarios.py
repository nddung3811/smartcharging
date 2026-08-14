import json
from copy import deepcopy

import pytest
from httpx import ASGITransport, AsyncClient

from src.api.errors import INTERNAL_ERROR_MESSAGE, INTERNAL_INVARIANT_MESSAGE, INVALID_INPUT_MESSAGE
from src.domain import (
    Charger,
    ConnectorType,
    EVRequest,
    ScenarioConfig,
    ScenarioKind,
    Station,
    TravelTimeMatrix,
)
from src.recommendation import BaselinePolicy
from src.simulation import run_all_baselines, run_scenario

pytestmark = pytest.mark.asyncio


def _payload(
    *,
    kind: str = "NORMAL_DEMAND",
    policy: str = "NEAREST_STATION",
    failures: list[dict[str, object]] | None = None,
    acceptance_probability: float = 1.0,
) -> dict[str, object]:
    return {
        "scenario": {
            "kind": kind,
            "seed": 42,
            "stations": [
                {
                    "id": "station-a",
                    "site_power_cap_kw": 50.0,
                    "chargers": [
                        {
                            "id": "charger-a",
                            "connector_type": "CCS2",
                            "max_power_kw": 50.0,
                            "status": "AVAILABLE",
                        }
                    ],
                },
                {
                    "id": "station-b",
                    "site_power_cap_kw": 50.0,
                    "chargers": [
                        {
                            "id": "charger-b",
                            "connector_type": "CCS2",
                            "max_power_kw": 50.0,
                            "status": "AVAILABLE",
                        }
                    ],
                },
            ],
            "travel_times": {
                "origin-a": {"station-a": 0, "station-b": 5},
                "station-a": {"station-a": 0, "station-b": 0},
                "station-b": {"station-a": 0, "station-b": 0},
            },
            "workload": [
                {
                    "id": "request-a",
                    "origin_id": "origin-a",
                    "required_connector_type": "CCS2",
                    "required_energy_kwh": 10.0,
                    "max_charge_power_kw": 50.0,
                    "arrival_minute": 0,
                    "deadline_minute": 60,
                    "max_wait_minutes": 30,
                }
            ],
            "charger_failure_events": failures if failures is not None else [],
        },
        "policy": policy,
        "k": 1,
        "acceptance_probability": acceptance_probability,
    }


def _failure_event() -> dict[str, object]:
    return {"station_id": "station-a", "charger_id": "charger-a", "occurred_minute": 1}


def _direct_config() -> ScenarioConfig:
    station_a = Station("station-a", 50.0, [Charger("charger-a", ConnectorType.CCS2, 50.0)])
    station_b = Station("station-b", 50.0, [Charger("charger-b", ConnectorType.CCS2, 50.0)])
    return ScenarioConfig(
        kind=ScenarioKind.NORMAL_DEMAND,
        seed=42,
        stations=(station_a, station_b),
        travel_time_matrix=TravelTimeMatrix(
            {
                "origin-a": {"station-a": 0, "station-b": 5},
                "station-a": {"station-a": 0, "station-b": 0},
                "station-b": {"station-a": 0, "station-b": 0},
            }
        ),
        workload=(EVRequest("request-a", "origin-a", ConnectorType.CCS2, 10.0, 50.0, 0, 60, 30),),
    )


def _scenario_result_json(result: object) -> dict[str, object]:
    """Build the public JSON expectation directly from immutable M1 result attributes."""

    # M1 result attributes are intentionally read directly; this helper must not use API DTO mappers.
    return {
        "scenario_kind": result.scenario_kind.value,  # type: ignore[attr-defined]
        "policy": result.policy.value,  # type: ignore[attr-defined]
        "seed": result.seed,  # type: ignore[attr-defined]
        "k": result.k,  # type: ignore[attr-defined]
        "acceptance_probability": result.acceptance_probability,  # type: ignore[attr-defined]
        "outcomes": [
            {
                "request_id": outcome.request_id,
                "final_status": outcome.final_status.value,
                "total_wait_minutes": outcome.total_wait_minutes,
                "replan_count": outcome.replan_count,
                "plan_history": [
                    {
                        "request_id": plan.request_id,
                        "station_id": plan.station_id,
                        "charger_id": plan.charger_id,
                        "start_minute": plan.start_minute,
                        "end_minute": plan.end_minute,
                        "allocated_power_kw": plan.allocated_power_kw,
                    }
                    for plan in outcome.plan_history
                ],
            }
            for outcome in result.outcomes  # type: ignore[attr-defined]
        ],
        "metrics": {
            "average_wait_minutes": result.metrics.average_wait_minutes,  # type: ignore[attr-defined]
            "unserved_rejected_rate": result.metrics.unserved_rejected_rate,  # type: ignore[attr-defined]
            "hard_constraint_violations": result.metrics.hard_constraint_violations,  # type: ignore[attr-defined]
        },
    }


@pytest.mark.parametrize("kind", ["NORMAL_DEMAND", "UNEVEN_DEMAND", "CHARGER_FAILURE"])
@pytest.mark.parametrize("policy", ["NEAREST_STATION", "LEAST_LOADED", "EARLIEST_COMPLETION"])
async def test_run_executes_all_scenario_and_policy_combinations(client, kind: str, policy: str) -> None:
    failures = [_failure_event()] if kind == "CHARGER_FAILURE" else []

    response = await client.post("/api/v1/scenarios/run", json=_payload(kind=kind, policy=policy, failures=failures))

    assert response.status_code == 200
    body = response.json()
    assert body["scenario_kind"] == kind
    assert body["policy"] == policy
    assert body["metrics"]["hard_constraint_violations"] == 0
    assert body["outcomes"][0]["request_id"] == "request-a"


@pytest.mark.parametrize("kind", ["NORMAL_DEMAND", "UNEVEN_DEMAND", "CHARGER_FAILURE"])
async def test_compare_returns_three_canonical_policy_results(client, kind: str) -> None:
    request = _payload(kind=kind, failures=[_failure_event()] if kind == "CHARGER_FAILURE" else [])
    request.pop("policy")

    response = await client.post("/api/v1/scenarios/compare", json=request)

    assert response.status_code == 200
    assert [item["policy"] for item in response.json()["results"]] == [
        "NEAREST_STATION",
        "LEAST_LOADED",
        "EARLIEST_COMPLETION",
    ]


async def test_run_response_matches_direct_m1_runner_field_by_field(client) -> None:
    direct_result = run_scenario(_direct_config(), BaselinePolicy.NEAREST_STATION, 1, 1.0)

    response = await client.post("/api/v1/scenarios/run", json=_payload())

    assert response.status_code == 200
    assert response.json() == _scenario_result_json(direct_result)


async def test_compare_response_matches_direct_m1_results_field_by_field(client) -> None:
    direct_results = run_all_baselines(_direct_config(), 1, 1.0)
    request = _payload()
    request.pop("policy")

    response = await client.post("/api/v1/scenarios/compare", json=request)

    assert response.status_code == 200
    assert response.json() == {"results": [_scenario_result_json(result) for result in direct_results]}


async def test_repeated_requests_are_deterministic_and_isolated(client) -> None:
    failure_payload = _payload(kind="CHARGER_FAILURE", failures=[_failure_event()])
    before = deepcopy(failure_payload)

    first = await client.post("/api/v1/scenarios/run", json=failure_payload)
    second = await client.post("/api/v1/scenarios/run", json=failure_payload)
    normal = await client.post("/api/v1/scenarios/run", json=_payload())

    assert first.status_code == second.status_code == normal.status_code == 200
    assert first.json() == second.json()
    assert normal.json()["outcomes"][0]["plan_history"][0]["station_id"] == "station-a"
    assert failure_payload == before


async def test_empty_workload_is_a_valid_empty_result(client) -> None:
    request = _payload()
    scenario = request["scenario"]
    assert isinstance(scenario, dict)
    scenario["workload"] = []

    response = await client.post("/api/v1/scenarios/run", json=request)

    assert response.status_code == 200
    assert response.json()["outcomes"] == []


async def test_initial_faulted_charger_is_preserved(client) -> None:
    request = _payload()
    scenario = request["scenario"]
    assert isinstance(scenario, dict)
    stations = scenario["stations"]
    assert isinstance(stations, list)
    stations[0]["chargers"][0]["status"] = "FAULTED"

    response = await client.post("/api/v1/scenarios/run", json=request)

    assert response.status_code == 200
    assert response.json()["outcomes"][0]["plan_history"][0]["station_id"] == "station-b"


async def test_duplicate_failure_events_are_accepted_deterministically(client) -> None:
    request = _payload(kind="CHARGER_FAILURE", failures=[_failure_event(), _failure_event()])

    first = await client.post("/api/v1/scenarios/run", json=request)
    second = await client.post("/api/v1/scenarios/run", json=request)

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()


async def test_unserved_outcome_can_keep_historical_plan_history(client) -> None:
    request = _payload(kind="CHARGER_FAILURE", failures=[_failure_event()])
    scenario = request["scenario"]
    assert isinstance(scenario, dict)
    scenario["stations"] = scenario["stations"][:1]
    scenario["travel_times"] = {
        origin: {"station-a": minutes["station-a"]} for origin, minutes in scenario["travel_times"].items()
    }

    response = await client.post("/api/v1/scenarios/run", json=request)

    assert response.status_code == 200
    outcome = response.json()["outcomes"][0]
    assert outcome["final_status"] == "UNSERVED"
    assert len(outcome["plan_history"]) == 1


async def test_rejected_outcome_has_empty_plan_history(client) -> None:
    response = await client.post("/api/v1/scenarios/run", json=_payload(acceptance_probability=0.0))

    assert response.status_code == 200
    outcome = response.json()["outcomes"][0]
    assert outcome["final_status"] == "REJECTED"
    assert outcome["plan_history"] == []


@pytest.mark.parametrize(
    ("mutate", "path"),
    [
        (lambda payload: payload.__setitem__("extra", True), "top level"),
        (lambda payload: payload["scenario"].__setitem__("extra", True), "scenario"),
        (lambda payload: payload["scenario"]["stations"][0].__setitem__("extra", True), "station"),
        (lambda payload: payload["scenario"]["stations"][0]["chargers"][0].__setitem__("extra", True), "charger"),
        (lambda payload: payload["scenario"]["workload"][0].__setitem__("extra", True), "request"),
        (lambda payload: payload["scenario"].__setitem__("kind", "UNKNOWN"), "enum"),
        (lambda payload: payload["scenario"]["workload"][0].__setitem__("arrival_minute", "0"), "numeric string"),
        (lambda payload: payload["scenario"]["workload"][0].__setitem__("arrival_minute", 0.0), "integer float"),
        (lambda payload: payload["scenario"]["workload"][0].__setitem__("arrival_minute", True), "integer bool"),
        (lambda payload: payload["scenario"]["stations"][0].__setitem__("site_power_cap_kw", "50.0"), "float string"),
        (lambda payload: payload["scenario"]["stations"][0].__setitem__("site_power_cap_kw", True), "float bool"),
        (lambda payload: payload.__setitem__("k", 0), "k"),
        (lambda payload: payload.__setitem__("acceptance_probability", 1.1), "probability"),
    ],
)
async def test_schema_invalid_inputs_use_normalized_422(client, mutate, path: str) -> None:
    request = _payload()
    mutate(request)

    response = await client.post("/api/v1/scenarios/run", json=request)

    assert response.status_code == 422, path
    assert response.json() == {"error": {"code": "INVALID_INPUT", "message": INVALID_INPUT_MESSAGE}}


@pytest.mark.parametrize("non_finite", [float("nan"), float("inf"), float("-inf")])
async def test_non_finite_float_is_rejected(client, non_finite: float) -> None:
    request = _payload()
    request["scenario"]["stations"][0]["site_power_cap_kw"] = non_finite

    response = await client.post(
        "/api/v1/scenarios/run",
        content=json.dumps(request, allow_nan=True),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload["scenario"].__setitem__("stations", []),
        lambda payload: payload["scenario"].__setitem__("stations", payload["scenario"]["stations"] * 2),
        lambda payload: payload["scenario"].__setitem__("workload", payload["scenario"]["workload"] * 2),
        lambda payload: payload["scenario"]["workload"][0].__setitem__("origin_id", "missing-origin"),
        lambda payload: payload["scenario"]["workload"][0].update({"arrival_minute": 10, "deadline_minute": 0}),
        lambda payload: payload["scenario"]["travel_times"].__setitem__("unused", {"station-a": 0}),
        lambda payload: payload["scenario"].__setitem__("kind", "CHARGER_FAILURE"),
        lambda payload: payload["scenario"].__setitem__("charger_failure_events", [_failure_event()]),
        lambda payload: payload["scenario"].__setitem__(
            "charger_failure_events", [{"station_id": "missing", "charger_id": "charger-a", "occurred_minute": 1}]
        ),
        lambda payload: payload["scenario"].__setitem__(
            "charger_failure_events", [{"station_id": "station-a", "charger_id": "missing", "occurred_minute": 1}]
        ),
    ],
)
async def test_domain_invalid_inputs_use_normalized_422(client, mutate) -> None:
    request = _payload()
    mutate(request)

    response = await client.post("/api/v1/scenarios/run", json=request)

    assert response.status_code == 422
    assert response.json() == {"error": {"code": "INVALID_INPUT", "message": INVALID_INPUT_MESSAGE}}


async def test_failure_station_requires_recovery_travel_coverage(client) -> None:
    request = _payload(kind="CHARGER_FAILURE", failures=[_failure_event()])
    request["scenario"]["travel_times"].pop("station-a")

    response = await client.post("/api/v1/scenarios/run", json=request)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"


async def test_compare_rejects_policy_field(client) -> None:
    request = _payload()
    request.pop("policy")
    request["policy"] = "NEAREST_STATION"

    response = await client.post("/api/v1/scenarios/compare", json=request)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"


async def test_runner_runtime_error_is_safe_invariant_500(client, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_runner(*_: object) -> object:
        raise RuntimeError("internal runner detail")

    monkeypatch.setattr("src.application.scenarios.run_scenario", fail_runner)

    response = await client.post("/api/v1/scenarios/run", json=_payload())

    assert response.status_code == 500
    assert response.json() == {"error": {"code": "INTERNAL_INVARIANT_ERROR", "message": INTERNAL_INVARIANT_MESSAGE}}
    assert "internal runner detail" not in response.text


async def test_unexpected_error_is_safe_internal_500(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.main import app

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as safe_client:

        def fail_service(*_: object) -> object:
            raise LookupError("unexpected internal detail")

        monkeypatch.setattr("src.api.routes.scenarios.run_scenario_from_input", fail_service)
        response = await safe_client.post("/api/v1/scenarios/run", json=_payload())

    assert response.status_code == 500
    assert response.json() == {"error": {"code": "INTERNAL_ERROR", "message": INTERNAL_ERROR_MESSAGE}}
    assert "unexpected internal detail" not in response.text


async def test_openapi_documents_strict_scenario_contract_and_no_retired_routes(client) -> None:
    response = await client.get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    assert "/api/v1/scenarios/run" in schema["paths"]
    assert "/api/v1/scenarios/compare" in schema["paths"]
    assert "/api/v1/chat" not in schema["paths"]
    assert "/api/v1/status" not in schema["paths"]
    assert schema["components"]["schemas"]["ScenarioRunRequest"]["additionalProperties"] is False
    assert schema["components"]["schemas"]["ScenarioRequest"]["additionalProperties"] is False
    assert schema["components"]["schemas"]["ChargerRequest"]["additionalProperties"] is False
    assert schema["components"]["schemas"]["StationRequest"]["additionalProperties"] is False
    assert schema["components"]["schemas"]["EVRequestRequest"]["additionalProperties"] is False
    assert schema["components"]["schemas"]["ChargerFailureEventRequest"]["additionalProperties"] is False
    assert schema["components"]["schemas"]["ScenarioKindValue"]["enum"] == [
        "NORMAL_DEMAND",
        "UNEVEN_DEMAND",
        "CHARGER_FAILURE",
    ]
    assert "plan_history" in schema["components"]["schemas"]["RequestOutcomeResponse"]["properties"]
    assert "metrics" in schema["components"]["schemas"]["ScenarioResultResponse"]["properties"]
    assert schema["components"]["schemas"]["BaselinePolicyValue"]["enum"] == [
        "NEAREST_STATION",
        "LEAST_LOADED",
        "EARLIEST_COMPLETION",
    ]
    travel_schema = schema["components"]["schemas"]["ScenarioRequest"]["properties"]["travel_times"]
    assert travel_schema["additionalProperties"]["additionalProperties"]["type"] == "integer"
    assert "AcceptedPlan" not in schema["components"]["schemas"]

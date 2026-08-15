"""Stateless M2.2 HTTP routes for the completed M1 scenario runner."""

from fastapi import APIRouter

from src.api.schemas.scenarios import (
    ScenarioCompareRequest,
    ScenarioCompareResponse,
    ScenarioResultResponse,
    ScenarioRunRequest,
)
from src.application.scenarios import run_all_baselines_from_input, run_scenario_from_input

router = APIRouter(prefix="/api/v1/scenarios", tags=["scenarios"])


@router.post("/run", response_model=ScenarioResultResponse)
def run_scenario_endpoint(request: ScenarioRunRequest) -> ScenarioResultResponse:
    """Run one approved M1 baseline through the application boundary."""

    result = run_scenario_from_input(request.to_application_input())
    return ScenarioResultResponse.from_result(result)


@router.post("/compare", response_model=ScenarioCompareResponse)
def compare_scenarios_endpoint(request: ScenarioCompareRequest) -> ScenarioCompareResponse:
    """Run all approved baselines in the M1 canonical policy order."""

    results = run_all_baselines_from_input(request.to_application_input())
    return ScenarioCompareResponse(results=tuple(ScenarioResultResponse.from_result(result) for result in results))

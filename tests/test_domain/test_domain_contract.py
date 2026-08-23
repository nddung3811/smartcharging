import pytest

from src.domain import (
    AcceptedPlan,
    Charger,
    ChargerStatus,
    ConnectorType,
    ConstraintViolation,
    ConstraintViolationCode,
    EVRequest,
    NetworkState,
    RecommendationReasonCode,
    Station,
    StationRecommendation,
    ValidationResult,
)


def test_charger_defaults_to_available() -> None:
    charger = Charger(id="charger-001", connector_type=ConnectorType.CCS2, max_power_kw=50.0)
    assert charger.status is ChargerStatus.AVAILABLE


@pytest.mark.parametrize("power_kw", [0.0, -1.0])
def test_charger_rejects_non_positive_power(power_kw: float) -> None:
    with pytest.raises(ValueError, match="max_power_kw"):
        Charger(id="charger-001", connector_type=ConnectorType.CCS2, max_power_kw=power_kw)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), True])
def test_domain_rejects_non_finite_energy_and_power(value: float) -> None:
    with pytest.raises(ValueError, match="max_power_kw"):
        Charger("charger-001", ConnectorType.CCS2, value)
    with pytest.raises(ValueError, match="site_power_cap_kw"):
        Station("station-001", value, [])
    with pytest.raises(ValueError, match="required_energy_kwh"):
        EVRequest("request-001", "origin-001", ConnectorType.CCS2, value, 50, 0, 60, 60)
    with pytest.raises(ValueError, match="max_charge_power_kw"):
        EVRequest("request-001", "origin-001", ConnectorType.CCS2, 5, value, 0, 60, 60)
    with pytest.raises(ValueError, match="allocated_power_kw"):
        AcceptedPlan("request-001", "station-001", "charger-001", 0, 60, value)


@pytest.mark.parametrize("value", [True, 1.5])
def test_domain_rejects_non_integer_minutes(value: object) -> None:
    with pytest.raises(ValueError):
        EVRequest(  # type: ignore[arg-type]
            "request-001", "origin-001", ConnectorType.CCS2, 5.0, 50.0, value, 60, 60
        )
    station = Station("station-001", 50.0, [])
    with pytest.raises(ValueError):
        NetworkState({"station-001": station}, value)  # type: ignore[arg-type]


def test_station_rejects_duplicate_charger_ids() -> None:
    charger = Charger(id="charger-001", connector_type=ConnectorType.CCS2, max_power_kw=50.0)
    with pytest.raises(ValueError, match="unique"):
        Station(id="station-001", site_power_cap_kw=100.0, chargers=[charger, charger])


def test_ev_request_is_immutable_and_validates_time_order() -> None:
    request = EVRequest("request-001", "origin-001", ConnectorType.CCS2, 20.0, 50.0, 10, 40, 15)
    with pytest.raises(ValueError, match="deadline_minute"):
        EVRequest("request-002", "origin-001", ConnectorType.CCS2, 20.0, 50.0, 41, 40, 15)
    with pytest.raises(AttributeError):
        request.id = "request-003"  # type: ignore[misc]


def test_network_state_requires_station_keys_to_match_ids() -> None:
    station = Station(id="station-001", site_power_cap_kw=50.0, chargers=[])
    with pytest.raises(ValueError, match="keys"):
        NetworkState(stations={"wrong-id": station}, current_minute=0)


def test_recommendation_carries_request_and_m1_reason_code() -> None:
    recommendation = StationRecommendation(
        "request-001", "station-001", 1, 10, 5, 30, 45, True, (RecommendationReasonCode.TRAVEL_TIME,)
    )
    assert recommendation.request_id == "request-001"


def test_validation_result_requires_consistent_violations() -> None:
    violation = ConstraintViolation(ConstraintViolationCode.CONNECTOR_MISMATCH, "charger-001")
    assert ValidationResult(is_valid=False, violations=(violation,)).violations == (violation,)
    with pytest.raises(ValueError, match="valid"):
        ValidationResult(is_valid=True, violations=(violation,))
    with pytest.raises(ValueError, match="invalid"):
        ValidationResult(is_valid=False, violations=())


def test_accepted_plan_has_only_successful_plan_fields() -> None:
    plan = AcceptedPlan("request-001", "station-001", "charger-001-01", 10, 40, 50.0)
    assert plan.end_minute == 40
    with pytest.raises(ValueError, match="end_minute"):
        AcceptedPlan("request-001", "station-001", "charger-001-01", 10, 10, 50.0)

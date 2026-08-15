from copy import deepcopy

import pytest

from src.application.errors import ApplicationInputError, ApplicationInvariantError
from src.application.recommendation_inputs import (
    CommittedPlanInput,
    RecommendationChargerInput,
    RecommendationEVRequestInput,
    RecommendationRequestInput,
    RecommendationSnapshotInput,
    RecommendationStationInput,
)
from src.application.recommendations import recommend_from_input
from src.domain import Charger, ConnectorType, EVRequest, NetworkState, Station, TravelTimeMatrix
from src.recommendation import BaselinePolicy, recommend_top_k


def _input(
    *,
    stations: tuple[RecommendationStationInput, ...] | None = None,
    plans: tuple[CommittedPlanInput, ...] = (),
    travel_times: dict[str, dict[str, int]] | None = None,
    policy: str = "NEAREST_STATION",
    k: int = 2,
) -> RecommendationRequestInput:
    actual_stations = stations or (
        RecommendationStationInput(
            "station-a", 100.0, (RecommendationChargerInput("charger-a", "CCS2", 50.0, "AVAILABLE"),)
        ),
        RecommendationStationInput(
            "station-b", 100.0, (RecommendationChargerInput("charger-b", "CCS2", 50.0, "AVAILABLE"),)
        ),
    )
    return RecommendationRequestInput(
        network_snapshot=RecommendationSnapshotInput(0, actual_stations, plans),
        request=RecommendationEVRequestInput("request-a", "origin-a", "CCS2", 10.0, 50.0, 0, 60, 30),
        travel_times=travel_times or {"origin-a": {"station-a": 0, "station-b": 5}},
        policy=policy,
        k=k,
    )


def test_application_constructs_m1_inputs_and_matches_direct_m1_result() -> None:
    recommendation_input = _input()
    stations = (
        Station("station-a", 100.0, [Charger("charger-a", ConnectorType.CCS2, 50.0)]),
        Station("station-b", 100.0, [Charger("charger-b", ConnectorType.CCS2, 50.0)]),
    )
    direct = recommend_top_k(
        NetworkState({station.id: station for station in stations}, 0),
        EVRequest("request-a", "origin-a", ConnectorType.CCS2, 10.0, 50.0, 0, 60, 30),
        TravelTimeMatrix({"origin-a": {"station-a": 0, "station-b": 5}}),
        BaselinePolicy.NEAREST_STATION,
        2,
    )

    assert recommend_from_input(recommendation_input) == direct


def test_application_accepts_unused_partial_travel_origin_without_mutation() -> None:
    travel_times = {
        "origin-a": {"station-a": 0, "station-b": 5},
        "unused-origin": {"station-a": 2},
    }
    recommendation_input = _input(travel_times=travel_times)
    before = deepcopy(travel_times)

    result = recommend_from_input(recommendation_input)

    assert result
    assert travel_times == before


@pytest.mark.parametrize(
    "stations,plans",
    [
        (
            (
                RecommendationStationInput("station-a", 50.0, ()),
                RecommendationStationInput("station-a", 50.0, ()),
            ),
            (),
        ),
        (
            (
                RecommendationStationInput(
                    "station-a",
                    50.0,
                    (
                        RecommendationChargerInput("charger-a", "CCS2", 50.0, "AVAILABLE"),
                        RecommendationChargerInput("charger-a", "CCS2", 50.0, "AVAILABLE"),
                    ),
                ),
            ),
            (),
        ),
        (
            (
                RecommendationStationInput(
                    "station-a", 50.0, (RecommendationChargerInput("charger-a", "CCS2", 50.0, "AVAILABLE"),)
                ),
            ),
            (CommittedPlanInput("other", "missing", "charger-a", 0, 10, 20.0),),
        ),
        (
            (
                RecommendationStationInput(
                    "station-a", 50.0, (RecommendationChargerInput("charger-a", "CCS2", 50.0, "AVAILABLE"),)
                ),
            ),
            (CommittedPlanInput("other", "station-a", "missing", 0, 10, 20.0),),
        ),
        (
            (
                RecommendationStationInput(
                    "station-a", 50.0, (RecommendationChargerInput("charger-a", "CCS2", 50.0, "AVAILABLE"),)
                ),
            ),
            (
                CommittedPlanInput("other", "station-a", "charger-a", 0, 10, 20.0),
                CommittedPlanInput("other", "station-a", "charger-a", 10, 20, 20.0),
            ),
        ),
        (
            (
                RecommendationStationInput(
                    "station-a", 50.0, (RecommendationChargerInput("charger-a", "CCS2", 50.0, "AVAILABLE"),)
                ),
            ),
            (
                CommittedPlanInput("other", "station-a", "charger-a", 0, 10, 20.0),
                CommittedPlanInput("other", "station-a", "charger-a", 0, 10, 20.0),
            ),
        ),
    ],
)
def test_snapshot_integrity_failures_are_application_input_errors(
    stations: tuple[RecommendationStationInput, ...], plans: tuple[CommittedPlanInput, ...]
) -> None:
    with pytest.raises(ApplicationInputError):
        recommend_from_input(_input(stations=stations, plans=plans, travel_times={"origin-a": {"station-a": 0}}))


def test_same_charger_id_in_different_stations_is_valid() -> None:
    stations = (
        RecommendationStationInput(
            "station-a", 50.0, (RecommendationChargerInput("charger", "CCS2", 50.0, "AVAILABLE"),)
        ),
        RecommendationStationInput(
            "station-b", 50.0, (RecommendationChargerInput("charger", "CCS2", 50.0, "AVAILABLE"),)
        ),
    )

    assert recommend_from_input(_input(stations=stations))


def test_construction_value_error_is_normalized() -> None:
    with pytest.raises(ApplicationInputError):
        recommend_from_input(_input(policy="NOT_A_POLICY"))


def test_direct_recommender_errors_are_normalized_narrowly(monkeypatch: pytest.MonkeyPatch) -> None:
    recommendation_input = _input()
    monkeypatch.setattr(
        "src.application.recommendations.recommend_top_k", lambda *_: (_ for _ in ()).throw(ValueError("bad input"))
    )
    with pytest.raises(ApplicationInputError):
        recommend_from_input(recommendation_input)

    monkeypatch.setattr(
        "src.application.recommendations.recommend_top_k", lambda *_: (_ for _ in ()).throw(RuntimeError("invariant"))
    )
    with pytest.raises(ApplicationInvariantError):
        recommend_from_input(recommendation_input)


def test_unexpected_recommender_error_is_not_reclassified(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "src.application.recommendations.recommend_top_k", lambda *_: (_ for _ in ()).throw(TypeError("unexpected"))
    )

    with pytest.raises(TypeError, match="unexpected"):
        recommend_from_input(_input())

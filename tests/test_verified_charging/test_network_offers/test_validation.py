from __future__ import annotations

from dataclasses import replace

import pytest

from src.verified_charging.domain.charging import Charger, ConnectorType, Station
from src.verified_charging.network_offers.contracts import (
    InitialNetworkRequest,
    NetworkOfferInputError,
    NetworkPolicy,
    NetworkSnapshotInput,
    StationTravelTime,
)
from src.verified_charging.network_offers.validation import validate_and_select_stations
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)


def _state(station_id: str, *, current: int = 0, session_id: str | None = None) -> StationRuntimeState:
    sessions = ()
    if session_id is not None:
        sessions = (
            RuntimeSession(
                session_id,
                station_id,
                ConnectorType.CCS2,
                current,
                60,
                None,
                5.0,
                50.0,
                RuntimePhase.WAITING,
                ServiceStatus.PROTECTED,
                None,
            ),
        )
    return StationRuntimeState(
        current,
        Station(station_id, 100.0, [Charger("c1", ConnectorType.CCS2, 60.0)]),
        sessions,
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )


def _request(**changes: object) -> InitialNetworkRequest:
    request = InitialNetworkRequest(
        "new",
        0,
        "origin",
        ConnectorType.CCS2,
        5.0,
        50.0,
        60,
        None,
        None,
        NetworkPolicy.EARLIEST_COMPLETION,
        (StationTravelTime("station-b", 8), StationTravelTime("station-a", 5)),
        5.0,
    )
    return replace(request, **changes)


def test_validation_selects_all_eligible_stations_in_stable_order() -> None:
    snapshot = NetworkSnapshotInput(0, (_state("station-b"), _state("station-a")))
    selected = validate_and_select_stations(snapshot, _request())
    assert [(item.state.station.id, item.travel_minutes, item.arrival_minute) for item in selected] == [
        ("station-a", 5, 5),
        ("station-b", 8, 8),
    ]


@pytest.mark.parametrize(
    ("snapshot", "network_request"),
    [
        (NetworkSnapshotInput(1, (_state("station-a"),)), _request()),
        (NetworkSnapshotInput(0, (_state("station-a"), _state("station-a"))), _request()),
        (NetworkSnapshotInput(0, (_state("station-a", current=1),)), _request()),
        (NetworkSnapshotInput(0, (_state("station-a", session_id="new"),)), _request()),
        (
            NetworkSnapshotInput(0, (_state("station-a", session_id="same"), _state("station-b", session_id="same"))),
            _request(),
        ),
    ],
)
def test_validation_rejects_time_station_and_network_identity_failures(
    snapshot: NetworkSnapshotInput, network_request: InitialNetworkRequest
) -> None:
    with pytest.raises(NetworkOfferInputError):
        validate_and_select_stations(snapshot, network_request)


def test_allowed_preferred_and_travel_contract() -> None:
    snapshot = NetworkSnapshotInput(0, (_state("station-a"), _state("station-b")))
    selected = validate_and_select_stations(
        snapshot,
        _request(
            allowed_station_ids=("station-b",),
            preferred_station_id="station-a",
            travel_times=(StationTravelTime("station-b", 8), StationTravelTime("station-a", 5)),
        ),
    )
    assert [item.state.station.id for item in selected] == ["station-b"]
    with pytest.raises(NetworkOfferInputError):
        validate_and_select_stations(snapshot, _request(allowed_station_ids=()))
    with pytest.raises(NetworkOfferInputError):
        validate_and_select_stations(
            snapshot,
            _request(policy=NetworkPolicy.PREFERRED_STATION, preferred_station_id=None),
        )
    with pytest.raises(NetworkOfferInputError):
        validate_and_select_stations(
            snapshot,
            _request(allowed_station_ids=("station-a",), travel_times=(StationTravelTime("station-b", 8),)),
        )
    with pytest.raises(NetworkOfferInputError):
        validate_and_select_stations(
            snapshot,
            _request(travel_times=(StationTravelTime("unknown", 1),)),
        )


@pytest.mark.parametrize(
    "travel",
    [float("nan"), float("inf"), float("-inf"), 2.5, -0.5, -1],
)
def test_validation_rejects_non_integer_and_non_finite_travel_minutes(travel: float) -> None:
    snapshot = NetworkSnapshotInput(0, (_state("station-a"), _state("station-b")))
    with pytest.raises(NetworkOfferInputError):
        validate_and_select_stations(
            snapshot,
            _request(travel_times=(StationTravelTime("station-a", travel), StationTravelTime("station-b", 8))),  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("travel", [0, 2, 15])
def test_validation_accepts_whole_minute_travel_and_keeps_integer_arrival(travel: int) -> None:
    snapshot = NetworkSnapshotInput(0, (_state("station-a"),))
    selected = validate_and_select_stations(
        snapshot,
        _request(allowed_station_ids=("station-a",), travel_times=(StationTravelTime("station-a", travel),)),
    )
    assert [(item.travel_minutes, item.arrival_minute) for item in selected] == [(travel, travel)]
    assert all(isinstance(item.arrival_minute, int) for item in selected)


@pytest.mark.parametrize("ignored_travel", [2.5, float("nan")])
def test_invalid_valued_travel_for_known_unevaluated_station_is_ignored(
    ignored_travel: float,
) -> None:
    snapshot = NetworkSnapshotInput(0, (_state("station-a"), _state("station-b")))
    selected = validate_and_select_stations(
        snapshot,
        _request(
            allowed_station_ids=("station-a",),
            travel_times=(
                StationTravelTime("station-a", 5),
                StationTravelTime("station-b", ignored_travel),  # type: ignore[arg-type]
            ),
        ),
    )
    assert [(item.state.station.id, item.travel_minutes, item.arrival_minute) for item in selected] == [
        ("station-a", 5, 5)
    ]

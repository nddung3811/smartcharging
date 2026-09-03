from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from src.integrations import state as state_adapter
from src.services import station as station_service
from src.services.routing import RouteMetric


class _StationRepository:
    def __init__(self, stations: list[Any]) -> None:
        self.stations = stations
        self.calls: list[dict[str, Any]] = []

    async def spatial_preselect(self, **kwargs: Any) -> list[tuple[Any, Decimal]]:
        self.calls.append(kwargs)
        limit = int(kwargs["limit"])
        return [(item, Decimal(index)) for index, item in enumerate(self.stations[:limit], start=1)]


class _Routing:
    def __init__(self, *, available: bool) -> None:
        self.available = available
        self.destination_counts: list[int] = []

    async def matrix(self, origin: Any, destinations: list[Any]) -> list[RouteMetric]:
        del origin
        self.destination_counts.append(len(destinations))
        if self.available:
            return [RouteMetric(Decimal("1"), Decimal("3"), "mapbox_driving") for _ in destinations]
        return [RouteMetric(None, None, "unavailable", "routing_provider_unavailable") for _ in destinations]


@pytest.mark.asyncio
async def test_nearby_service_preselects_before_bounded_routing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stations = [SimpleNamespace(latitude=Decimal("21"), longitude=Decimal("105.8")) for _ in range(40)]
    repository = _StationRepository(stations)
    routing = _Routing(available=True)
    service = station_service.StationService(SimpleNamespace())
    service.stations = repository  # type: ignore[assignment]
    monkeypatch.setattr(station_service, "RoutingService", lambda: routing)

    results = await service.nearby(
        Decimal("21"),
        Decimal("105.8"),
        Decimal("20"),
    )

    assert repository.calls[0]["limit"] == 24
    assert routing.destination_counts == [24]
    assert len(results) == 24


@pytest.mark.asyncio
async def test_verified_state_routes_only_spatial_shortlist_and_fails_truthfully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stations = []
    for index in range(40):
        connector = SimpleNamespace(connector_type="ccs2")
        charger = SimpleNamespace(connectors=[connector])
        stations.append(
            SimpleNamespace(
                id=uuid.UUID(int=index + 1),
                latitude=Decimal("21"),
                longitude=Decimal("105.8"),
                chargers=[charger],
            )
        )
    repository = _StationRepository(stations)
    routing = _Routing(available=False)
    monkeypatch.setattr(state_adapter, "StationRepository", lambda db: repository)
    adapter = state_adapter.PostgreSQLVerifiedStateAdapter(
        SimpleNamespace(),  # type: ignore[arg-type]
        routing=routing,  # type: ignore[arg-type]
    )
    request = SimpleNamespace(
        origin_latitude=Decimal("21"),
        origin_longitude=Decimal("105.8"),
        max_search_radius_km=Decimal("20"),
        preferred_station_id=None,
        connector_capabilities=[
            {"connector_type": "type_2", "max_power_kw": "11"},
            {"connector_type": "ccs2", "max_power_kw": "150"},
        ],
    )

    with pytest.raises(state_adapter.VerifiedStateAdapterError, match="available Mapbox"):
        await adapter.load_for_request(request)

    assert repository.calls[0]["limit"] == 24
    assert repository.calls[0]["connector_types"] == ("type_2", "ccs2")
    assert routing.destination_counts == [24]

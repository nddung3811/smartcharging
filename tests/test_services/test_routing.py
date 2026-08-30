from decimal import Decimal

import httpx
import pytest

from src.services.routing import RoutingService


class FakeResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {
            "distances": [[1250.0, 2500.0]],
            "durations": [[180.0, 360.0]],
        }


class FakeClient:
    def __init__(self) -> None:
        self.url = ""
        self.params: dict = {}

    async def get(self, url: str, *, params: dict) -> FakeResponse:
        self.url = url
        self.params = params
        return FakeResponse()


class SingleDestinationResponse(FakeResponse):
    def json(self) -> dict:
        return {
            "distances": [[0, 1250.0], [1250.0, 0]],
            "durations": [[0, 180.0], [180.0, 0]],
        }


class SingleDestinationClient(FakeClient):
    async def get(self, url: str, *, params: dict) -> SingleDestinationResponse:
        self.url = url
        self.params = params
        return SingleDestinationResponse()


class FlakyClient(FakeClient):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    async def get(self, url: str, *, params: dict) -> FakeResponse:
        self.calls += 1
        if self.calls == 1:
            raise httpx.ReadTimeout("temporary routing timeout")
        return await super().get(url, params=params)


class FailedClient(FakeClient):
    async def get(self, url: str, *, params: dict) -> FakeResponse:
        del url, params
        raise httpx.ReadTimeout("routing unavailable")


class NoRouteResponse(FakeResponse):
    def json(self) -> dict:
        return {
            "distances": [[0, None], [None, 0]],
            "durations": [[0, None], [None, 0]],
        }


class NoRouteClient(FakeClient):
    async def get(self, url: str, *, params: dict) -> NoRouteResponse:
        self.url = url
        self.params = params
        return NoRouteResponse()


@pytest.mark.asyncio
async def test_mapbox_matrix_uses_driving_profile_and_converts_units() -> None:
    client = FakeClient()
    results = await RoutingService()._matrix_batch(
        client,
        (Decimal("21.028511"), Decimal("105.804817")),
        [
            (Decimal("21.038511"), Decimal("105.814817")),
            (Decimal("21.048511"), Decimal("105.824817")),
        ],
    )

    assert "/directions-matrix/v1/mapbox/driving/" in client.url
    assert client.params["sources"] == "0"
    assert client.params["destinations"] == "1;2"
    assert client.params["annotations"] == "distance,duration"
    assert client.params["access_token"]
    assert [item.distance_km for item in results] == [
        Decimal("1.25"),
        Decimal("2.5"),
    ]
    assert [item.duration_minutes for item in results] == [
        Decimal("3"),
        Decimal("6"),
    ]
    assert all(item.source == "mapbox_driving" for item in results)


@pytest.mark.asyncio
async def test_single_destination_uses_full_matrix_required_by_mapbox() -> None:
    client = SingleDestinationClient()
    results = await RoutingService()._matrix_batch(
        client,
        (Decimal("21.028511"), Decimal("105.804817")),
        [(Decimal("21.038511"), Decimal("105.814817"))],
    )

    assert "sources" not in client.params
    assert "destinations" not in client.params
    assert results[0].distance_km == Decimal("1.25")
    assert results[0].duration_minutes == Decimal("3")


@pytest.mark.asyncio
async def test_transient_mapbox_failure_is_retried_before_fallback() -> None:
    client = FlakyClient()
    results = await RoutingService()._matrix_batch(
        client,
        (Decimal("21.028511"), Decimal("105.804817")),
        [
            (Decimal("21.038511"), Decimal("105.814817")),
            (Decimal("21.048511"), Decimal("105.824817")),
        ],
    )

    assert client.calls == 2
    assert all(item.source == "mapbox_driving" for item in results)


@pytest.mark.asyncio
async def test_provider_failure_does_not_fabricate_distance_or_eta() -> None:
    results = await RoutingService()._matrix_batch(
        FailedClient(),
        (Decimal("21.028511"), Decimal("105.804817")),
        [(Decimal("21.038511"), Decimal("105.814817"))],
    )

    assert results[0].source == "unavailable"
    assert results[0].reason_code == "routing_provider_unavailable"
    assert results[0].distance_km is None
    assert results[0].duration_minutes is None


@pytest.mark.asyncio
async def test_provider_no_route_does_not_fabricate_distance_or_eta() -> None:
    results = await RoutingService()._matrix_batch(
        NoRouteClient(),
        (Decimal("21.028511"), Decimal("105.804817")),
        [(Decimal("21.038511"), Decimal("105.814817"))],
    )

    assert results[0].source == "unavailable"
    assert results[0].reason_code == "routing_provider_no_route"
    assert results[0].distance_km is None
    assert results[0].duration_minutes is None

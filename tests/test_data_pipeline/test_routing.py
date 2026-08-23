import json
import threading
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest

from src.data_pipeline.routing import OSRMTableRoutingProvider, RoadRoute, RoutingCacheSettings, RoutingError


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


DESTINATIONS = (("a", 3.0, 4.0), ("b", 5.0, 6.0))


def _provider(*, clock=None, ttl_seconds=30.0, max_entries=256, origin_precision=4) -> OSRMTableRoutingProvider:
    return OSRMTableRoutingProvider(
        "http://osrm",
        cache_settings=RoutingCacheSettings(
            ttl_seconds=ttl_seconds,
            max_entries=max_entries,
            origin_precision=origin_precision,
        ),
        clock=clock or time.monotonic,
    )


def test_osrm_table_request_and_candidate_mapping() -> None:
    captured = []

    def opener(url, timeout):
        captured.append(url)
        return _Response({"code": "Ok", "durations": [[120, 300]], "distances": [[1000, 2500]]})

    with patch("src.data_pipeline.routing.urlopen", opener):
        routes = OSRMTableRoutingProvider("https://router").route_table(1, 2, (("a", 3, 4), ("b", 5, 6)))
    query = parse_qs(urlparse(captured[0]).query)
    assert query["sources"] == ["0"] and query["destinations"] == ["1;2"]
    assert "/2,1;4,3;6,5" in captured[0]
    assert [(route.station_id, route.travel_time_min, route.road_distance_km) for route in routes] == [
        ("a", 2, 1.0),
        ("b", 5, 2.5),
    ]


def test_identical_table_request_uses_authoritative_osrm_cache_and_preserves_evidence() -> None:
    calls = []

    def opener(url, timeout):
        calls.append((url, timeout))
        return _Response({"code": "Ok", "durations": [[120, 300]], "distances": [[1000, 2500]]})

    provider = _provider()
    with patch("src.data_pipeline.routing.urlopen", opener):
        first = provider.route_table(1, 2, DESTINATIONS)
        second = provider.route_table(1, 2, DESTINATIONS)

    assert len(calls) == 1
    assert second == first
    assert [
        (route.station_id, route.road_distance_km, route.travel_time_min, route.routing_source) for route in second
    ] == [
        ("a", 1.0, 2, "OSRM_TABLE"),
        ("b", 2.5, 5, "OSRM_TABLE"),
    ]


def test_origin_quantization_reuses_only_the_same_configured_cell() -> None:
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        return _Response({"code": "Ok", "durations": [[60, 60]], "distances": [[100, 100]]})

    provider = _provider(origin_precision=4)
    with patch("src.data_pipeline.routing.urlopen", opener):
        provider.route_table(21.12341, 105.12341, DESTINATIONS)
        provider.route_table(21.12344, 105.12344, DESTINATIONS)
        provider.route_table(21.12351, 105.12351, DESTINATIONS)

    assert len(calls) == 2


def test_destination_list_and_order_are_part_of_cache_key() -> None:
    calls = []

    def opener(url, *_args, **_kwargs):
        calls.append(1)
        count = len(parse_qs(urlparse(url).query)["destinations"][0].split(";"))
        return _Response({"code": "Ok", "durations": [[60] * count], "distances": [[100] * count]})

    provider = _provider()
    with patch("src.data_pipeline.routing.urlopen", opener):
        provider.route_table(1, 2, DESTINATIONS)
        provider.route_table(1, 2, DESTINATIONS[:1])
        reordered = provider.route_table(1, 2, tuple(reversed(DESTINATIONS)))

    assert len(calls) == 3
    assert [route.station_id for route in reordered] == ["b", "a"]


def test_expired_cache_entry_refreshes_without_serving_stale_route() -> None:
    clock = _Clock()
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        value = len(calls) * 100
        return _Response({"code": "Ok", "durations": [[60, 60]], "distances": [[value, value]]})

    provider = _provider(clock=clock, ttl_seconds=5)
    with patch("src.data_pipeline.routing.urlopen", opener):
        first = provider.route_table(1, 2, DESTINATIONS)
        clock.now = 5
        refreshed = provider.route_table(1, 2, DESTINATIONS)

    assert len(calls) == 2
    assert first[0].road_distance_km == 0.1
    assert refreshed[0].road_distance_km == 0.2


def test_bounded_cache_evicts_least_recently_used_entry_safely() -> None:
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        return _Response({"code": "Ok", "durations": [[60, 60]], "distances": [[100, 100]]})

    provider = _provider(max_entries=2)
    with patch("src.data_pipeline.routing.urlopen", opener):
        provider.route_table(1, 2, DESTINATIONS)
        provider.route_table(2, 2, DESTINATIONS)
        provider.route_table(3, 2, DESTINATIONS)
        provider.route_table(1, 2, DESTINATIONS)

    assert len(calls) == 4
    assert len(provider._cache) == 2


def test_concurrent_cache_access_remains_consistent() -> None:
    calls = []
    calls_lock = threading.Lock()
    results = []
    errors = []

    def opener(*_args, **_kwargs):
        with calls_lock:
            calls.append(1)
        time.sleep(0.005)
        return _Response({"code": "Ok", "durations": [[60, 60]], "distances": [[100, 100]]})

    provider = _provider(max_entries=2)

    def route() -> None:
        try:
            results.append(provider.route_table(1, 2, DESTINATIONS))
        except Exception as error:  # pragma: no cover - assertion below provides the failure evidence.
            errors.append(error)

    with patch("src.data_pipeline.routing.urlopen", opener):
        threads = [threading.Thread(target=route) for _ in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    assert calls
    assert not errors
    assert len(results) == 12
    assert all(result == results[0] for result in results)
    assert len(provider._cache) == 1


def test_routing_error_is_not_cached_or_replaced_with_haversine() -> None:
    calls = []

    def opener(*_args, **_kwargs):
        calls.append(1)
        raise OSError("unavailable")

    provider = _provider()
    with patch("src.data_pipeline.routing.urlopen", opener):
        with pytest.raises(RoutingError, match="OSRM table request failed"):
            provider.route_table(1, 2, DESTINATIONS)
        with pytest.raises(RoutingError, match="OSRM table request failed"):
            provider.route_table(1, 2, DESTINATIONS)

    assert len(calls) == 2
    assert not provider._cache


def test_cache_emits_hit_miss_and_osrm_duration_diagnostics(caplog: pytest.LogCaptureFixture) -> None:
    provider = _provider()
    with patch(
        "src.data_pipeline.routing.urlopen",
        lambda *_args, **_kwargs: _Response({"code": "Ok", "durations": [[60, 60]], "distances": [[100, 100]]}),
    ):
        with caplog.at_level("INFO"):
            provider.route_table(1, 2, DESTINATIONS)
            provider.route_table(1, 2, DESTINATIONS)

    assert "routing_cache_miss" in caplog.text
    assert "routing_cache_hit" in caplog.text
    assert "osrm_table_request_completed" in caplog.text


def test_cached_table_response_has_lower_synthetic_latency() -> None:
    calls = []

    def delayed_opener(*_args, **_kwargs):
        calls.append(1)
        time.sleep(0.02)
        return _Response({"code": "Ok", "durations": [[60, 60]], "distances": [[100, 100]]})

    provider = _provider()
    with patch("src.data_pipeline.routing.urlopen", delayed_opener):
        started = time.perf_counter()
        provider.route_table(1, 2, DESTINATIONS)
        uncached_latency = time.perf_counter() - started
        started = time.perf_counter()
        provider.route_table(1, 2, DESTINATIONS)
        cached_latency = time.perf_counter() - started

    assert len(calls) == 1
    assert cached_latency < uncached_latency


@pytest.mark.parametrize(
    "payload",
    [
        {"code": "Ok", "durations": [[None]], "distances": [[1]]},
        {"code": "Ok", "durations": [[1]], "distances": [[1], [2]]},
    ],
)
def test_osrm_rejects_unreachable_or_malformed_matrix(payload) -> None:
    with patch("src.data_pipeline.routing.urlopen", lambda *args, **kwargs: _Response(payload)):
        with pytest.raises(RoutingError):
            OSRMTableRoutingProvider("https://router").route_table(1, 2, (("a", 3, 4),))


@pytest.mark.parametrize(
    ("distance", "minutes"),
    [(float("nan"), 1), (float("inf"), 1), (-1.0, 1), (1.0, -1), (1.0, True)],
)
def test_road_route_rejects_invalid_numeric_evidence(distance, minutes) -> None:
    with pytest.raises(ValueError):
        RoadRoute("station", distance, minutes, "OSRM_TABLE")

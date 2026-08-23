import json
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest

from src.data_pipeline.routing import OSRMTableRoutingProvider, RoadRoute, RoutingError


class _Response:
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return json.dumps(self.payload).encode()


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
    assert [(route.station_id, route.travel_time_min, route.road_distance_km) for route in routes] == [("a", 2, 1.0), ("b", 5, 2.5)]


@pytest.mark.parametrize("payload", [{"code":"Ok", "durations":[[None]], "distances":[[1]]}, {"code":"Ok", "durations":[[1]], "distances":[[1],[2]]}])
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

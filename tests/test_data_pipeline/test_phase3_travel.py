from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.data_pipeline.adapters.osrm import OSRMConfig
from src.data_pipeline.contracts import ProvenanceType
from src.data_pipeline.travel import (
    CachedTravelMatrixProvider,
    MissingTravelPairError,
    build_osrm_matrix,
    load_travel_matrix_cache,
    write_travel_matrix_cache,
)

ROOT = Path(__file__).parents[2]


def _matrix():
    response = json.loads((ROOT / "tests" / "fixtures" / "osrm" / "table_response.json").read_text())
    return build_osrm_matrix(
        response=response,
        origin_ids=("origin-001", "origin-002", "origin-003"),
        station_ids=("station-001", "station-002", "station-003"),
        osm_snapshot_id="osm-osrm-recorded-fixture-2026-08",
        routing_engine_version="5.27.1-fixture",
        routing_profile="driving",
        matrix_id="osrm-matrix-fixture-v1",
        origin_coordinates={
            "origin-001": (21.0278, 105.8342),
            "origin-002": (21.0288, 105.8352),
            "origin-003": (21.0298, 105.8362),
        },
        station_coordinates={
            "station-001": (21.0308, 105.8372),
            "station-002": (21.0318, 105.8382),
            "station-003": (21.0328, 105.8392),
        },
        generated_at="2026-08-22T00:00:00+00:00",
    )


def test_osrm_matrix_preserves_derived_provenance_and_ceil_policy() -> None:
    matrix = _matrix()

    assert matrix.provenance.provenance_type is ProvenanceType.DERIVED
    assert matrix.to_domain(("origin-001",), ("station-002",)).minutes_between("origin-001", "station-002") == 11


def test_osrm_matrix_cache_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "travel_matrix.json"
    write_travel_matrix_cache(_matrix(), path)

    loaded = load_travel_matrix_cache(path)
    assert loaded.matrix_id == "osrm-matrix-fixture-v1"
    assert (
        loaded.to_domain(loaded.origin_ids, loaded.station_ids).minutes_by_origin
        == _matrix().to_domain(loaded.origin_ids, loaded.station_ids).minutes_by_origin
    )


def test_osrm_matrix_rejects_unreachable_pair() -> None:
    response = {"code": "Ok", "durations": [[None]], "distances": [[None]]}

    with pytest.raises(MissingTravelPairError, match="unreachable"):
        build_osrm_matrix(
            response=response,
            origin_ids=("origin-001",),
            station_ids=("station-001",),
            osm_snapshot_id="osm-fixture",
            routing_engine_version="5.27.1",
            routing_profile="driving",
        )


def test_osrm_config_is_environment_driven(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OSRM_BASE_URL", "http://osrm.example")
    monkeypatch.setenv("OSRM_ROUTING_PROFILE", "car")
    assert OSRMConfig.from_environment().base_url == "http://osrm.example"
    assert OSRMConfig.from_environment().routing_profile == "car"


def test_cached_provider_rejects_missing_pair() -> None:
    matrix = _matrix()
    provider = CachedTravelMatrixProvider(matrix)

    with pytest.raises(MissingTravelPairError):
        provider.resolve(("missing-origin",), ("station-001",), object())

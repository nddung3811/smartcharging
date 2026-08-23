from src.data_pipeline.connector_enrichment import enrich_from_osm
from src.data_pipeline.station_registry import RegistryStation
from src.domain.charging import ConnectorType


def _station() -> RegistryStation:
    return RegistryStation("s", "Demo Station", None, 21.0, 105.0, (), 1, 60, 60, None, None, "VGreen", None)


def test_explicit_osm_socket_enrichment_retains_provenance() -> None:
    station = enrich_from_osm((_station(),), ({"type": "node", "id": 1, "lat": 21.0, "lon": 105.0, "tags": {"socket:type2_combo": "yes"}},))[0]
    assert station.connector_types == (ConnectorType.CCS2,)
    assert station.connector_provenance["external_source_id"] == "osm:node:1"


def test_ambiguous_multiple_osm_matches_is_rejected() -> None:
    sources = tuple({"type": "node", "id": index, "lat": 21.0, "lon": 105.0, "tags": {"socket:type2_combo": "yes"}} for index in (1, 2))
    assert enrich_from_osm((_station(),), sources)[0].connector_types == ()

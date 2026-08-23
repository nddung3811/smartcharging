from pathlib import Path

from src.data_pipeline.station_registry import build_registry, spatial_preselect
from src.domain.charging import ConnectorType


def _build(tmp_path: Path):
    source = tmp_path / "supply.csv"
    source.write_text(
        "station_id,name,lat,lng,max_power_kw,num_connectors,connector_types,province_code\n"
        "near,Near,21.00,105.00,60,1,['CCS2-60kW'],HNO\n"
        "far,Far,21.20,105.20,120,2,['Combo 2-120kW'],HNO\n"
        "ac,AC,21.01,105.01,11,1,['AC-11kW'],HNO\n",
        encoding="utf-8",
    )
    canonical = [
        {"station_id": "near", "site_power_kw": 50, "max_power_kw_asset": 60, "n_guns_installed": 1},
        {"station_id": "far", "site_power_kw": 80, "max_power_kw_asset": 120, "n_guns_installed": 2},
        {"station_id": "ac", "site_power_kw": 11, "max_power_kw_asset": 11, "n_guns_installed": 1},
    ]
    return build_registry(source, canonical)


def test_location_and_connector_bound_candidate_discovery(tmp_path: Path) -> None:
    registry, report = _build(tmp_path)
    candidates = spatial_preselect(registry, latitude=21.0, longitude=105.0, connector_type=ConnectorType.CCS2, limit=1)
    assert report.retained_rows == 2
    assert [station.station_id for station, _ in candidates] == ["near"]


def test_candidate_discovery_changes_with_driver_location_and_is_bounded(tmp_path: Path) -> None:
    registry, _ = _build(tmp_path)
    near = spatial_preselect(registry, latitude=21.0, longitude=105.0, connector_type=ConnectorType.CCS2, limit=2)
    far = spatial_preselect(registry, latitude=21.2, longitude=105.2, connector_type=ConnectorType.CCS2, limit=2)
    assert near[0][0].station_id == "near"
    assert far[0][0].station_id == "far"
    assert len(near) == 2


def test_missing_site_power_is_rejected_instead_of_using_nameplate(tmp_path: Path) -> None:
    registry, report = _build(tmp_path)
    assert registry
    registry, report = build_registry(tmp_path / "supply.csv", [])
    assert registry == ()
    assert report.missing_site_power == 3


def test_ambiguous_generic_dc_is_not_silently_mapped_to_ccs2(tmp_path: Path) -> None:
    source = tmp_path / "supply.csv"
    source.write_text("station_id,name,lat,lng,max_power_kw,num_connectors,connector_types\n"
                      "ambiguous,Ambiguous,21,105,60,1,['DC-60kW']\n", encoding="utf-8")
    registry, report = build_registry(source, [{"station_id": "ambiguous", "site_power_kw": 60,
                                                 "max_power_kw_asset": 60, "n_guns_installed": 1}])
    assert registry == ()
    assert report.excluded_ambiguous_connector == 1


def test_simulated_connector_is_explicit_for_generic_dc_demo_registry(tmp_path: Path) -> None:
    source = tmp_path / "supply.csv"
    source.write_text("station_id,name,lat,lng,max_power_kw,num_connectors,connector_types\n"
                      "demo,Demo,21,105,60,1,['DC-60kW']\n", encoding="utf-8")
    registry, _ = build_registry(source, [{"station_id": "demo", "site_power_kw": 60,
                                           "max_power_kw_asset": 60, "n_guns_installed": 1}],
                                 simulated_connector=ConnectorType.CCS2)
    assert registry[0].connector_types == (ConnectorType.CCS2,)
    assert registry[0].connector_provenance["match_confidence"] == "P036_SIMULATED"

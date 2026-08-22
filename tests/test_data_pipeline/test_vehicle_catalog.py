import json
from pathlib import Path

import pytest

from src.data_pipeline.reference_data import ReferenceProvenance
from src.data_pipeline.vehicle_catalog import VehicleCatalog
from src.domain.charging import ConnectorType


def _payload() -> dict:
    return json.loads(Path("data/reference/vehicle_catalog.json").read_text(encoding="utf-8"))


def _write(tmp_path: Path, payload: dict, *, allow_nan: bool = True) -> Path:
    path = tmp_path / "vehicles.json"
    path.write_text(json.dumps(payload, allow_nan=allow_nan), encoding="utf-8")
    return path


def test_catalog_loads_with_versions_unique_ids_and_deterministic_order() -> None:
    catalog = VehicleCatalog()
    records = catalog.list()
    assert catalog.schema_version == "1.0"
    assert catalog.dataset_version == "p036-demo-v1"
    assert len(records) == 10
    assert [item.vehicle_id for item in records] == sorted(item.vehicle_id for item in records)
    assert len({item.vehicle_id for item in records}) == len(records)
    assert catalog.get("vinfast-vf6-plus").variant == "Plus"
    assert catalog.get("vinfast-vf7-eco").model == "VF 7"


def test_catalog_values_are_positive_finite_and_provenance_is_explicit() -> None:
    for vehicle in VehicleCatalog().list():
        assert vehicle.battery_usable_kwh > 0
        assert vehicle.max_dc_charge_kw > 0
        assert vehicle.max_ac_charge_kw is None or vehicle.max_ac_charge_kw > 0
        assert vehicle.provenance in ReferenceProvenance
        assert vehicle.connector_dc is ConnectorType.CCS2
        assert vehicle.field_provenance["battery_usable_kwh"] in ReferenceProvenance


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), float("-inf"), 0, -1])
def test_catalog_rejects_invalid_required_numbers(tmp_path: Path, invalid: float) -> None:
    payload = _payload()
    payload["vehicles"][0]["battery_usable_kwh"] = invalid
    with pytest.raises(ValueError):
        VehicleCatalog(_write(tmp_path, payload))


def test_catalog_rejects_duplicate_malformed_and_unsupported_connector(tmp_path: Path) -> None:
    payload = _payload()
    payload["vehicles"].append(dict(payload["vehicles"][0]))
    with pytest.raises(ValueError, match="unique"):
        VehicleCatalog(_write(tmp_path, payload))
    payload = _payload()
    payload["vehicles"][0]["connector_dc"] = "NACS"
    with pytest.raises(ValueError, match="connector_dc"):
        VehicleCatalog(_write(tmp_path, payload))
    payload = _payload()
    del payload["vehicles"][0]["manufacturer"]
    with pytest.raises(ValueError, match="manufacturer"):
        VehicleCatalog(_write(tmp_path, payload))


def test_public_record_cannot_mask_simulated_field_provenance(tmp_path: Path) -> None:
    payload = _payload()
    payload["vehicles"][1]["provenance"] = "PUBLIC_SOURCE"
    payload["vehicles"][1]["field_provenance"]["max_dc_charge_kw"] = "P036_SIMULATED"
    with pytest.raises(ValueError, match="must not mask"):
        VehicleCatalog(_write(tmp_path, payload))


def test_soc_derivation_is_exact_and_maps_to_canonical_product_fields() -> None:
    derived = VehicleCatalog().derive_request("vinfast-vf5-plus", 20, 80)
    assert derived.required_energy_kwh == pytest.approx(37.23 * 0.6)
    assert derived.max_charge_power_kw == 50
    assert derived.connector_type is ConnectorType.CCS2
    assert set(derived.to_dict()) == {
        "vehicle_id",
        "required_energy_kwh",
        "max_charge_power_kw",
        "connector_type",
        "charging_mode",
        "dataset_version",
    }
    assert not any("soc" in field.lower() for field in derived.__dataclass_fields__)


@pytest.mark.parametrize("current,target", [(0, 0), (50, 50), (80, 20), (-1, 20), (0, 101), (float("nan"), 80)])
def test_soc_derivation_rejects_invalid_ranges(current: float, target: float) -> None:
    with pytest.raises(ValueError):
        VehicleCatalog().derive_request("vinfast-vf5-plus", current, target)


def test_unknown_vehicle_and_unsupported_ac_derivation_are_explicit() -> None:
    with pytest.raises(KeyError, match="unknown vehicle_id"):
        VehicleCatalog().get("missing")
    with pytest.raises(ValueError, match="DC derivation only"):
        VehicleCatalog().derive_request("vinfast-vf5-plus", 20, 80, "AC")


def test_warm_catalog_operations_do_not_reread_json(monkeypatch: pytest.MonkeyPatch) -> None:
    original = Path.read_text
    reads = 0

    def counting_read(path: Path, *args: object, **kwargs: object) -> str:
        nonlocal reads
        reads += 1
        return original(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", counting_read)
    catalog = VehicleCatalog()
    assert reads == 1
    for _ in range(10):
        catalog.list()
        catalog.get("vinfast-vf5-plus")
        catalog.derive_request("vinfast-vf5-plus", 20, 80)
    assert reads == 1

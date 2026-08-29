from __future__ import annotations

import copy
import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from scripts import import_reference_data as importer
from src.core.connectors import ConnectorContractError
from src.db.models.catalog import CatalogStatus, VehicleModel
from src.db.models.electricity_tariff import ElectricityTariff
from src.db.models.station import ChargingStation

MIGRATION_CATALOG = {
    "VF3": ("18.64", None, "25", ["ccs2"]),
    "VF5": ("37.23", "6.6", "50", ["ccs2", "type_2"]),
    "VF6": ("59.60", "7.2", "100", ["ccs2", "type_2"]),
    "VF7_ECO": ("59.60", "7.2", "110", ["ccs2", "type_2"]),
    "VF7_PLUS": ("70", "7.2", "110", ["ccs2", "type_2"]),
    "VF8_ECO": ("87.70", "11", "150", ["ccs2", "type_2"]),
    "VF8_PLUS": ("87.70", "11", "150", ["ccs2", "type_2"]),
    "VF9_ECO": ("106", "11", "250", ["ccs2", "type_2"]),
    "VF9_PLUS": ("123", "11", "300", ["ccs2", "type_2"]),
}


def _vehicle_model(
    code: str,
    values: tuple[str, str | None, str, list[str]],
    *,
    model_id: uuid.UUID | None = None,
    status: CatalogStatus = CatalogStatus.PUBLISHED,
) -> VehicleModel:
    battery, ac_power, dc_power, connectors = values
    return VehicleModel(
        id=model_id or uuid.uuid4(),
        code=code,
        manufacturer="VinFast",
        display_name=code,
        variant=None,
        battery_capacity_kwh=Decimal(battery),
        max_ac_power_kw=Decimal(ac_power) if ac_power is not None else None,
        max_dc_power_kw=Decimal(dc_power),
        connector_types=connectors,
        charging_efficiency=Decimal("0.9"),
        energy_consumption_kwh_per_100_km=Decimal("20"),
        source="vinfast_ev_charging_specs.md",
        specification_version=1,
        status=status,
    )


class _ScalarRows:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return self._rows


class FakeImportSession:
    def __init__(
        self,
        models: list[VehicleModel],
        stations: list[ChargingStation] | None = None,
    ) -> None:
        self.models = models
        self.stations = stations or []
        self.tariffs: list[ElectricityTariff] = []
        self.commit_calls = 0
        self.rollback_calls = 0
        self._model_snapshot: list[VehicleModel] = []
        self._model_values: dict[uuid.UUID, tuple[str, CatalogStatus]] = {}
        self._tariff_snapshot: list[ElectricityTariff] = []

    async def __aenter__(self) -> FakeImportSession:
        self._model_snapshot = list(self.models)
        self._model_values = {model.id: (model.code, model.status) for model in self.models}
        self._tariff_snapshot = list(self.tariffs)
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    async def scalar(self, statement: Any) -> VehicleModel | int | None:
        sql = str(statement)
        code = statement.compile().params["code_1"]
        matches = [model for model in self.models if model.code == code]
        if "max(vehicle_models.specification_version)" in sql:
            return max((model.specification_version for model in matches), default=None)
        return max(matches, key=lambda model: model.specification_version, default=None)

    async def scalars(self, statement: Any) -> _ScalarRows:
        entity = statement.column_descriptions[0]["entity"]
        if entity is ChargingStation:
            return _ScalarRows(self.stations)
        raise AssertionError(f"Unexpected scalar collection query: {statement}")

    async def execute(self, statement: Any) -> None:
        if getattr(getattr(statement, "table", None), "name", None) != "electricity_tariffs":
            raise AssertionError(f"Unexpected mutation: {statement}")
        self.tariffs.clear()

    def add(self, instance: Any) -> None:
        if isinstance(instance, VehicleModel):
            if instance.id is None:
                instance.id = uuid.uuid4()
            self.models.append(instance)
            return
        if isinstance(instance, ElectricityTariff):
            if instance.id is None:
                instance.id = uuid.uuid4()
            self.tariffs.append(instance)
            return
        raise AssertionError(f"Importer must not create {type(instance).__name__}")

    async def commit(self) -> None:
        self.commit_calls += 1

    async def rollback(self) -> None:
        self.rollback_calls += 1
        self.models[:] = self._model_snapshot
        for model in self.models:
            model.code, model.status = self._model_values[model.id]
        self.tariffs[:] = self._tariff_snapshot


def _seed_models() -> list[VehicleModel]:
    return [_vehicle_model(code, values) for code, values in MIGRATION_CATALOG.items()]


def _patch_session(monkeypatch: pytest.MonkeyPatch, session: FakeImportSession) -> None:
    monkeypatch.setattr(importer, "AsyncSessionLocal", lambda: session)


@pytest.mark.asyncio
async def test_import_is_canonical_versioned_and_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    models = _seed_models()
    old_vf8 = next(model for model in models if model.code == "VF8_ECO")
    old_vf8_id = old_vf8.id
    vehicle_reference = SimpleNamespace(vehicle_model_id=old_vf8_id)
    station = ChargingStation(
        id=uuid.uuid4(),
        code="  Station-A  ",
        name="Station A",
        latitude=Decimal("10.0"),
        longitude=Decimal("106.0"),
        timezone="Asia/Ho_Chi_Minh",
        status="active",
        grid_power_limit_kw=Decimal("100"),
        reserved_power_kw=Decimal("0"),
    )
    session = FakeImportSession(models, [station])
    _patch_session(monkeypatch, session)

    first = await importer.import_reference_data()

    assert first["created"] == 0
    assert first["unchanged"] == 4
    assert first["versioned"] == 1
    assert first["conflict"] == 5
    assert first["skipped"] == 0
    assert len(first["dataset_checksum"]) == 64
    assert len(models) == len(MIGRATION_CATALOG) + 1
    assert not any(model.code.startswith("vinfast-") for model in models)

    vf8_versions = sorted(
        (model for model in models if model.code == "VF8_ECO"),
        key=lambda model: model.specification_version,
    )
    assert [(model.specification_version, model.status) for model in vf8_versions] == [
        (1, CatalogStatus.RETIRED),
        (2, CatalogStatus.PUBLISHED),
    ]
    assert vf8_versions[0].id == old_vf8_id
    assert vf8_versions[0].max_dc_power_kw == Decimal("150")
    assert vehicle_reference.vehicle_model_id == vf8_versions[0].id
    assert vf8_versions[1].max_dc_power_kw == Decimal("149")
    assert vf8_versions[1].metadata_json["provenance"] == "PUBLIC_SOURCE"

    conflicts = {item["reference_id"]: item for item in first["items"] if item["outcome"] == "conflict"}
    assert {"vinfast-vf7-plus", "vinfast-vf9-eco", "vinfast-vf9-plus"} <= conflicts.keys()
    assert all(item["provenance"] == "P036_SIMULATED" for item in conflicts.values())
    assert all(not item["has_publish_authority"] for item in conflicts.values())
    assert all(model.status == CatalogStatus.PUBLISHED for model in models if model.code.startswith("VF9"))

    assert first["stations"] == 1
    assert first["tariff_windows"] == 49
    assert len(session.tariffs) == 49
    assert all(":vn-demo-tou-premium:" in tariff.name for tariff in session.tariffs)

    second = await importer.import_reference_data()

    assert second["created"] == 0
    assert second["unchanged"] == 5
    assert second["versioned"] == 0
    assert second["conflict"] == 5
    assert second["skipped"] == 0
    assert len(models) == len(MIGRATION_CATALOG) + 1
    assert len(session.tariffs) == 49
    assert session.commit_calls == 2


@pytest.mark.asyncio
async def test_dry_run_reports_without_persisting(monkeypatch: pytest.MonkeyPatch) -> None:
    models = _seed_models()
    original = [(model.id, model.code, model.status) for model in models]
    session = FakeImportSession(models)
    _patch_session(monkeypatch, session)

    report = await importer.import_reference_data(dry_run=True)

    assert report["dry_run"] is True
    assert report["versioned"] == 1
    assert [(model.id, model.code, model.status) for model in models] == original
    assert len(models) == len(MIGRATION_CATALOG)
    assert session.rollback_calls == 1
    assert session.commit_calls == 0


@pytest.mark.asyncio
async def test_existing_reference_alias_is_retired_without_replacing_canonical_fk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    models = _seed_models()
    alias = _vehicle_model("vinfast-vf7-plus", MIGRATION_CATALOG["VF7_PLUS"])
    models.append(alias)
    session = FakeImportSession(models)
    _patch_session(monkeypatch, session)

    await importer.import_reference_data()

    assert alias in models
    assert alias.code == "vinfast-vf7-plus"
    assert alias.status == CatalogStatus.RETIRED
    assert len([model for model in models if model.code == "VF7_PLUS"]) == 1


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("connector_dc", "NACS", ConnectorContractError),
        ("max_dc_charge_kw", 0, ValueError),
        ("battery_usable_kwh", "NaN", ValueError),
    ],
)
def test_vehicle_reference_validation_rejects_invalid_boundary_values(
    field: str,
    value: object,
    error: type[Exception],
) -> None:
    catalog = importer._load("vehicle_catalog.json")
    catalog = copy.deepcopy(catalog)
    catalog["vehicles"][0][field] = value

    with pytest.raises(error):
        importer._validated_vehicle_references(catalog)


def test_every_reference_identity_maps_to_existing_canonical_code() -> None:
    catalog = importer._load("vehicle_catalog.json")

    mapped = [importer.canonical_vehicle_code(item) for item in catalog["vehicles"]]

    assert set(mapped) <= set(MIGRATION_CATALOG)
    assert "VF7_PLUS" in mapped
    assert "VF9_ECO" in mapped
    assert "VF9_PLUS" in mapped

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from src.core.connectors import (
    ConnectorContractError,
    ConnectorType,
    normalize_connector,
)
from src.db.models.charging_request import ChargingRequestStatus
from src.integrations.connectors import (
    VerifiedConnectorUnsupportedError,
    build_verified_capability_snapshot,
    to_verified_connector,
)
from src.schemas.catalog import ChargerTypeCreate, VehicleModelCreate
from src.schemas.charger import ChargerBase
from src.schemas.station import ChargerMixItem, StationProvisionCreate
from src.services.base import BusinessRuleError
from src.services.station import StationService
from src.services.vehicle import _preferred_verified_capability
from src.services.verified_decision import VerifiedDecisionService
from src.verified_charging.domain.charging import (
    ConnectorType as VerifiedConnectorType,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("type_2", ConnectorType.TYPE_2),
        ("TYPE2", ConnectorType.TYPE_2),
        ("Type 2", ConnectorType.TYPE_2),
        ("ccs2", ConnectorType.CCS2),
        ("CCS2", ConnectorType.CCS2),
        ("chademo", ConnectorType.CHADEMO),
        ("CHADEMO", ConnectorType.CHADEMO),
        ("gb_t", ConnectorType.GB_T),
        ("GB/T", ConnectorType.GB_T),
        ("Other", ConnectorType.OTHER),
    ],
)
def test_connector_normalizer_accepts_only_explicit_aliases(
    raw: str,
    expected: ConnectorType,
) -> None:
    assert normalize_connector(raw) is expected


@pytest.mark.parametrize("raw", ["ccs", "combo_2", "", None, 2])
def test_connector_normalizer_rejects_unknown_values(raw: object) -> None:
    with pytest.raises(ConnectorContractError) as error:
        normalize_connector(raw)
    assert error.value.reason_code == "unsupported_connector"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("TYPE2", VerifiedConnectorType.TYPE_2),
        ("CCS2", VerifiedConnectorType.CCS2),
        ("chademo", VerifiedConnectorType.CHADEMO),
    ],
)
def test_verified_adapter_maps_only_supported_connectors(
    raw: str,
    expected: VerifiedConnectorType,
) -> None:
    assert to_verified_connector(raw) is expected


@pytest.mark.parametrize("raw", ["GB/T", "OTHER"])
def test_verified_adapter_returns_structured_unsupported_reason(raw: str) -> None:
    with pytest.raises(VerifiedConnectorUnsupportedError) as error:
        to_verified_connector(raw)
    assert error.value.reason_code == "verified_connector_unsupported"
    assert "no implicit mapping" in str(error.value)


def test_catalog_and_charger_api_boundaries_normalize_connector_values() -> None:
    vehicle = VehicleModelCreate(
        code="VF_TEST",
        manufacturer="VinFast",
        display_name="VF Test",
        battery_capacity_kwh=Decimal("50"),
        max_ac_power_kw=Decimal("11"),
        max_dc_power_kw=Decimal("100"),
        connector_types=["CCS2", "TYPE2"],
        source="test",
    )
    charger_type = ChargerTypeCreate(
        code="DC_TEST",
        display_name="DC Test",
        charging_mode="dc",
        rated_power_kw=Decimal("60"),
        connector_count=1,
        connector_type="CHADEMO",
        connector_max_power_kw=Decimal("60"),
        power_sharing_policy={},
        source="test",
    )
    charger = ChargerBase(
        code="charger-1",
        connector_type="GB/T",
        max_power_kw=Decimal("60"),
    )

    assert vehicle.connector_types == [ConnectorType.CCS2, ConnectorType.TYPE_2]
    assert charger_type.connector_type is ConnectorType.CHADEMO
    assert charger.connector_type is ConnectorType.GB_T


def test_catalog_boundary_rejects_duplicate_aliases() -> None:
    with pytest.raises(ValidationError, match="must not contain duplicates"):
        VehicleModelCreate(
            code="VF_TEST",
            manufacturer="VinFast",
            display_name="VF Test",
            battery_capacity_kwh=Decimal("50"),
            connector_types=["TYPE2", "type_2"],
            source="test",
        )


def test_vehicle_snapshot_uses_declared_verified_capability_without_ccs2_fallback() -> None:
    chademo_model = SimpleNamespace(
        connector_types=["TYPE2", "CHADEMO"],
        max_ac_power_kw=Decimal("11"),
        max_dc_power_kw=Decimal("50"),
    )
    type_2_only_model = SimpleNamespace(
        connector_types=["TYPE2"],
        max_ac_power_kw=Decimal("7.2"),
        max_dc_power_kw=Decimal("50"),
    )

    assert _preferred_verified_capability(chademo_model) == (
        ConnectorType.CHADEMO,
        Decimal("50"),
    )
    assert _preferred_verified_capability(type_2_only_model) == (
        ConnectorType.TYPE_2,
        Decimal("7.2"),
    )


def test_multi_connector_snapshot_uses_exact_ac_and_dc_power() -> None:
    capabilities = build_verified_capability_snapshot(
        ["TYPE2", "CCS2", "GB/T"],
        max_ac_power_kw=Decimal("11"),
        max_dc_power_kw=Decimal("150"),
    )

    assert [(item.connector_type, item.max_power_kw) for item in capabilities] == [
        (ConnectorType.TYPE_2, Decimal("11")),
        (ConnectorType.CCS2, Decimal("150")),
    ]


def test_unsupported_only_vehicle_capability_has_structured_reason() -> None:
    with pytest.raises(VerifiedConnectorUnsupportedError) as error:
        build_verified_capability_snapshot(
            ["GB/T", "Other"],
            max_ac_power_kw=Decimal("11"),
            max_dc_power_kw=Decimal("150"),
        )

    assert error.value.reason_code == "verified_connector_unsupported"


def test_verified_service_accepts_exact_type_2_capability() -> None:
    request = SimpleNamespace(
        status=ChargingRequestStatus.PENDING,
        departure_time=datetime.now(UTC) + timedelta(hours=1),
        required_energy_kwh=Decimal("10"),
        vehicle=SimpleNamespace(
            connector_type=ConnectorType.TYPE_2,
            max_charging_power_kw=Decimal("11"),
        ),
    )

    VerifiedDecisionService._validate_request(request)


class _StationSession:
    def __init__(self) -> None:
        self.added: list[Any] = []

    def in_transaction(self) -> bool:
        return True

    def add(self, value: Any) -> None:
        self.added.append(value)


class _StationRepository:
    def __init__(self) -> None:
        self.created = False

    async def get_by_code(self, code: str) -> None:
        return None

    async def create(self, values: dict[str, Any]) -> Any:
        self.created = True
        return SimpleNamespace(id=uuid.uuid4())


class _ChargerTypeRepository:
    def __init__(self, values: dict[uuid.UUID, Any]) -> None:
        self.values = values

    async def get_published(self, type_id: uuid.UUID) -> Any:
        return self.values.get(type_id)


@pytest.mark.asyncio
async def test_station_mix_is_fully_validated_before_station_mutation() -> None:
    valid_id = uuid.uuid4()
    invalid_id = uuid.uuid4()
    session = _StationSession()
    service = StationService(session)  # type: ignore[arg-type]
    stations = _StationRepository()
    service.stations = stations  # type: ignore[assignment]
    service.charger_types = _ChargerTypeRepository(  # type: ignore[assignment]
        {
            valid_id: SimpleNamespace(connector_type="CCS2"),
            invalid_id: SimpleNamespace(connector_type="not-a-connector"),
        }
    )
    payload = StationProvisionCreate(
        code="station-test",
        name="Station Test",
        latitude=Decimal("21.0"),
        longitude=Decimal("105.8"),
        grid_power_limit_kw=Decimal("120"),
        charger_mix=[
            ChargerMixItem(charger_type_id=valid_id, quantity=1),
            ChargerMixItem(charger_type_id=invalid_id, quantity=1),
        ],
    )

    with pytest.raises(BusinessRuleError) as error:
        await service.provision(payload)

    assert error.value.detail_code == "unsupported_connector"
    assert stations.created is False
    assert session.added == []

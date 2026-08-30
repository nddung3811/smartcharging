"""Canonical validation and row construction for station provisioning paths."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from src.core.connectors import ConnectorContractError, ConnectorType, normalize_connector
from src.db.models.catalog import ChargerType
from src.db.models.charger import ChargerStatus, ConnectorStatus
from src.db.models.pricing import DEFAULT_IDLE_FEE_TIERS
from src.schemas.station import ChargerMixItem, StationProvisionCreate
from src.services.base import BusinessRuleError, ResourceNotFoundError


@dataclass(frozen=True, slots=True)
class ResolvedChargerMix:
    quantity: int
    charger_type: ChargerType
    connector_type: ConnectorType


@dataclass(frozen=True, slots=True)
class ProvisioningRows:
    chargers: list[dict[str, Any]]
    connectors: list[dict[str, Any]]


def canonical_station_code(value: str) -> str:
    return value.strip().upper()


def resolve_station_charger_mix(
    mixes: Sequence[ChargerMixItem],
    templates_by_id: Mapping[uuid.UUID, ChargerType],
) -> list[ResolvedChargerMix]:
    positive = [item for item in mixes if item.quantity > 0]
    if not positive:
        raise BusinessRuleError(
            "At least one charger is required",
            detail_code="station_charger_required",
        )
    resolved: list[ResolvedChargerMix] = []
    for mix in positive:
        charger_type = templates_by_id.get(mix.charger_type_id)
        if charger_type is None:
            raise ResourceNotFoundError("Published charger type not found")
        try:
            connector_type = normalize_connector(charger_type.connector_type)
        except ConnectorContractError as exc:
            raise BusinessRuleError(str(exc), detail_code=exc.reason_code) from exc
        resolved.append(ResolvedChargerMix(mix.quantity, charger_type, connector_type))
    return resolved


def station_values(
    payload: StationProvisionCreate,
    *,
    station_id: uuid.UUID | None = None,
    metadata_json: dict[str, Any] | None = None,
) -> dict[str, Any]:
    values = payload.model_dump(exclude={"charger_mix", "idempotency_key"})
    values.update(
        code=canonical_station_code(payload.code),
        provisioning_key=payload.idempotency_key,
    )
    if station_id is not None:
        values["id"] = station_id
    if metadata_json is not None:
        values["metadata_json"] = metadata_json
    return values


def equipment_rows(
    station_id: uuid.UUID,
    station_code: str,
    resolved_mixes: Sequence[ResolvedChargerMix],
) -> ProvisioningRows:
    chargers: list[dict[str, Any]] = []
    connectors: list[dict[str, Any]] = []
    sequence = 1
    for resolved in resolved_mixes:
        template = resolved.charger_type
        for _ in range(resolved.quantity):
            charger_id = uuid.uuid4()
            chargers.append(
                {
                    "id": charger_id,
                    "station_id": station_id,
                    "charger_type_id": template.id,
                    "code": f"{station_code}-{template.code}-{sequence:03d}",
                    "name": f"{template.display_name} #{sequence}",
                    "status": ChargerStatus.AVAILABLE,
                    "connector_type": resolved.connector_type,
                    "max_power_kw": template.connector_max_power_kw * template.connector_count,
                    "current_power_kw": Decimal("0"),
                    "is_enabled": True,
                }
            )
            connectors.extend(
                {
                    "id": uuid.uuid4(),
                    "charger_id": charger_id,
                    "connector_number": connector_number,
                    "connector_type": resolved.connector_type,
                    "max_power_kw": template.connector_max_power_kw,
                    "current_power_kw": Decimal("0"),
                    "status": ConnectorStatus.AVAILABLE,
                }
                for connector_number in range(1, template.connector_count + 1)
            )
            sequence += 1
    return ProvisioningRows(chargers, connectors)


def pricing_policy_values(station_id: uuid.UUID, effective_from: datetime) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "station_id": station_id,
        "name": "VinFast standard charging",
        "version": 1,
        "currency": "VND",
        "energy_rate_vnd_per_kwh": Decimal("3858"),
        "idle_fee_tiers": list(DEFAULT_IDLE_FEE_TIERS),
        "effective_from": effective_from,
        "effective_to": None,
        "is_active": True,
    }

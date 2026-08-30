"""Immutable connector capability records used at charging-request boundaries."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from src.core.connectors import ConnectorType, normalize_connector


class ConnectorCapabilityContractError(ValueError):
    """A capability snapshot is malformed and cannot enter optimization."""

    reason_code = "invalid_connector_capability_snapshot"


@dataclass(frozen=True, slots=True)
class ConnectorCapability:
    connector_type: ConnectorType
    max_power_kw: Decimal

    def __post_init__(self) -> None:
        if self.max_power_kw <= 0 or not self.max_power_kw.is_finite():
            raise ConnectorCapabilityContractError("connector capability power must be positive and finite")

    def as_record(self) -> dict[str, str]:
        return {
            "connector_type": self.connector_type.value,
            "max_power_kw": str(self.max_power_kw),
        }


def parse_connector_capabilities(records: object) -> tuple[ConnectorCapability, ...]:
    if not isinstance(records, list) or not records:
        raise ConnectorCapabilityContractError("connector capability snapshot must be a non-empty list")
    capabilities: list[ConnectorCapability] = []
    seen: set[ConnectorType] = set()
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ConnectorCapabilityContractError(f"connector capability {index} must be an object")
        try:
            connector = normalize_connector(record.get("connector_type"))
            power = Decimal(str(record.get("max_power_kw")))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ConnectorCapabilityContractError(f"connector capability {index} is invalid") from exc
        if connector in seen:
            raise ConnectorCapabilityContractError("connector capability types must be unique")
        seen.add(connector)
        capabilities.append(ConnectorCapability(connector, power))
    return tuple(capabilities)


def serialize_connector_capabilities(
    capabilities: Iterable[ConnectorCapability],
) -> list[dict[str, str]]:
    values = tuple(capabilities)
    if not values:
        raise ConnectorCapabilityContractError("connector capability snapshot must not be empty")
    return [item.as_record() for item in values]


def capability_records(value: Any) -> list[dict[str, str]]:
    """Return a validated JSON-safe copy for API/audit output."""

    return serialize_connector_capabilities(parse_connector_capabilities(value))

"""Typed connector adapter into the existing verified charging engine."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Final

from src.core.connectors import ConnectorContractError, ConnectorType, normalize_connector
from src.core.vehicle_capabilities import ConnectorCapability
from src.verified_charging.domain.charging import ConnectorType as VerifiedConnectorType

_VERIFIED_CONNECTOR_MAP: Final[dict[ConnectorType, VerifiedConnectorType]] = {
    ConnectorType.TYPE_2: VerifiedConnectorType.TYPE_2,
    ConnectorType.CCS2: VerifiedConnectorType.CCS2,
    ConnectorType.CHADEMO: VerifiedConnectorType.CHADEMO,
}
VERIFIED_SUPPORTED_CONNECTORS: Final[frozenset[ConnectorType]] = frozenset(_VERIFIED_CONNECTOR_MAP)


class VerifiedConnectorUnsupportedError(ConnectorContractError):
    """The connector is canonical but unsupported by the verified engine."""

    reason_code = "verified_connector_unsupported"

    def __init__(self, connector: ConnectorType) -> None:
        self.connector = connector
        ValueError.__init__(
            self,
            f"verified engine does not support connector '{connector.value}'; "
            "supported connectors: type_2, ccs2, chademo; no implicit mapping is applied",
        )


def to_verified_connector(value: object) -> VerifiedConnectorType:
    """Map only capabilities the verified engine actually implements."""

    connector = normalize_connector(value)
    try:
        return _VERIFIED_CONNECTOR_MAP[connector]
    except KeyError as exc:
        raise VerifiedConnectorUnsupportedError(connector) from exc


class ConnectorCapabilityPowerError(ConnectorContractError):
    """A declared connector lacks an exact catalog power limit."""

    reason_code = "connector_capability_power_missing"

    def __init__(self, connector: ConnectorType) -> None:
        self.connector = connector
        ValueError.__init__(
            self,
            f"connector '{connector.value}' has no verified catalog power limit",
        )


def build_verified_capability_snapshot(
    connector_types: Iterable[object],
    *,
    max_ac_power_kw: Decimal | None,
    max_dc_power_kw: Decimal | None,
) -> tuple[ConnectorCapability, ...]:
    """Build exact supported capabilities without inferring connector semantics."""

    capabilities: list[ConnectorCapability] = []
    unsupported: list[ConnectorType] = []
    seen: set[ConnectorType] = set()
    for value in connector_types:
        connector = normalize_connector(value)
        if connector in seen:
            continue
        seen.add(connector)
        try:
            to_verified_connector(connector)
        except VerifiedConnectorUnsupportedError:
            unsupported.append(connector)
            continue
        power = max_ac_power_kw if connector is ConnectorType.TYPE_2 else max_dc_power_kw
        if power is None:
            raise ConnectorCapabilityPowerError(connector)
        capabilities.append(ConnectorCapability(connector, Decimal(power)))
    if capabilities:
        return tuple(capabilities)
    if unsupported:
        raise VerifiedConnectorUnsupportedError(unsupported[0])
    raise ConnectorCapabilityPowerError(ConnectorType.OTHER)

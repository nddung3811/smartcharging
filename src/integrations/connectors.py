"""Typed connector adapter into the existing verified charging engine."""

from __future__ import annotations

from typing import Final

from src.core.connectors import ConnectorContractError, ConnectorType, normalize_connector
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

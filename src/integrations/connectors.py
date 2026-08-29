"""Typed connector adapter into the existing verified charging engine."""

from __future__ import annotations

from src.core.connectors import ConnectorContractError, ConnectorType, normalize_connector
from src.verified_charging.domain.charging import ConnectorType as VerifiedConnectorType


class VerifiedConnectorUnsupportedError(ConnectorContractError):
    """The connector is canonical but unsupported by the verified engine."""

    reason_code = "verified_connector_unsupported"

    def __init__(self, connector: ConnectorType) -> None:
        self.connector = connector
        ValueError.__init__(
            self,
            f"verified engine does not support connector '{connector.value}'; "
            "supported connectors: ccs2, chademo; no implicit mapping is applied",
        )


def to_verified_connector(value: object) -> VerifiedConnectorType:
    """Map only capabilities the verified engine actually implements."""

    connector = normalize_connector(value)
    if connector is ConnectorType.CCS2:
        return VerifiedConnectorType.CCS2
    if connector is ConnectorType.CHADEMO:
        return VerifiedConnectorType.CHADEMO
    raise VerifiedConnectorUnsupportedError(connector)

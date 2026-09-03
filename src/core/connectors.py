"""Canonical application connector contract and boundary normalization."""

from __future__ import annotations

from enum import StrEnum
from typing import Final


class ConnectorType(StrEnum):
    """Connector values persisted by the application and exposed by its API."""

    TYPE_2 = "type_2"
    CCS2 = "ccs2"
    CHADEMO = "chademo"
    GB_T = "gb_t"
    OTHER = "other"


class ConnectorContractError(ValueError):
    """A connector value cannot be normalized into the application contract."""

    reason_code = "unsupported_connector"

    def __init__(self, value: object, *, field_name: str = "connector_type") -> None:
        self.value = value
        self.field_name = field_name
        super().__init__(f"{field_name} must be one of: type_2, ccs2, chademo, gb_t, other")


_ALIASES: Final[dict[str, ConnectorType]] = {
    "type_2": ConnectorType.TYPE_2,
    "type2": ConnectorType.TYPE_2,
    "type 2": ConnectorType.TYPE_2,
    "ccs2": ConnectorType.CCS2,
    "chademo": ConnectorType.CHADEMO,
    "gb_t": ConnectorType.GB_T,
    "gb/t": ConnectorType.GB_T,
    "gb-t": ConnectorType.GB_T,
    "other": ConnectorType.OTHER,
}


def normalize_connector(
    value: object,
    *,
    field_name: str = "connector_type",
) -> ConnectorType:
    """Normalize an explicit alias; never infer a nearby connector type."""

    if isinstance(value, ConnectorType):
        return value
    if isinstance(value, str):
        try:
            return _ALIASES[value.strip().lower()]
        except KeyError as exc:
            raise ConnectorContractError(value, field_name=field_name) from exc
    raise ConnectorContractError(value, field_name=field_name)

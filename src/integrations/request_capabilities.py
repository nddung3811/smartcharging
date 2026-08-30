"""Adapters from durable request capability snapshots into verified contracts."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from src.core.connectors import normalize_connector
from src.core.vehicle_capabilities import ConnectorCapability, parse_connector_capabilities
from src.integrations.connectors import to_verified_connector
from src.verified_charging.network_offers.contracts import VehicleConnectorCapability


def application_request_capabilities(request: Any) -> tuple[ConnectorCapability, ...]:
    """Read the immutable snapshot, with deterministic legacy-row fallback."""

    records = getattr(request, "connector_capabilities", None)
    if records:
        return parse_connector_capabilities(records)
    vehicle = request.vehicle
    return (
        ConnectorCapability(
            normalize_connector(vehicle.connector_type),
            Decimal(vehicle.max_charging_power_kw),
        ),
    )


def verified_request_capabilities(request: Any) -> tuple[VehicleConnectorCapability, ...]:
    return tuple(
        VehicleConnectorCapability(
            to_verified_connector(item.connector_type),
            float(item.max_power_kw),
        )
        for item in application_request_capabilities(request)
    )

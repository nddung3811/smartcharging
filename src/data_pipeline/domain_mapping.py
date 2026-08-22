"""Explicit mapping from canonical Phase 1 records to P-036 domain objects."""

from __future__ import annotations

from src.data_pipeline.contracts import (
    CanonicalCharger,
    CanonicalConnectorType,
    CanonicalVehicle,
)
from src.domain import Charger, ChargerStatus, ConnectorType, EVRequest, Station


class UnsupportedConnectorMappingError(ValueError):
    """A canonical connector has no safe equivalent in the current domain."""


def map_connector(connector_type: CanonicalConnectorType) -> ConnectorType:
    if connector_type is CanonicalConnectorType.CCS2_DC:
        return ConnectorType.CCS2
    if connector_type is CanonicalConnectorType.CHADEMO:
        return ConnectorType.CHADEMO
    raise UnsupportedConnectorMappingError("TYPE2_AC is not supported by the current P-036 ConnectorType contract")


def map_charger(canonical: CanonicalCharger, *, charger_id: str) -> Charger:
    return Charger(
        id=charger_id,
        connector_type=map_connector(canonical.connector_type),
        max_power_kw=canonical.rated_power_kw,
        status=ChargerStatus.AVAILABLE,
    )


def map_station(
    station_id: str,
    site_power_cap_kw: float,
    charger_records: tuple[CanonicalCharger, ...],
) -> Station:
    if not charger_records:
        raise ValueError("station requires at least one canonical charger")
    return Station(
        id=station_id,
        site_power_cap_kw=site_power_cap_kw,
        chargers=[
            map_charger(record, charger_id=f"{station_id}-{record.charger_catalog_id}") for record in charger_records
        ],
    )


def map_request(
    *,
    request_id: str,
    origin_id: str,
    vehicle: CanonicalVehicle,
    connector_type: CanonicalConnectorType,
    required_energy_kwh: float,
    arrival_minute: int,
    deadline_minute: int,
    max_wait_minutes: int,
) -> EVRequest:
    if connector_type not in vehicle.connector_types:
        raise ValueError(f"vehicle {vehicle.vehicle_model}/{vehicle.variant} lacks requested connector")
    max_power = vehicle.max_power_for(connector_type)
    if max_power is None:
        raise ValueError(
            f"vehicle {vehicle.vehicle_model}/{vehicle.variant} has unknown power for {connector_type.value}"
        )
    return EVRequest(
        id=request_id,
        origin_id=origin_id,
        required_connector_type=map_connector(connector_type),
        required_energy_kwh=required_energy_kwh,
        max_charge_power_kw=max_power,
        arrival_minute=arrival_minute,
        deadline_minute=deadline_minute,
        max_wait_minutes=max_wait_minutes,
    )

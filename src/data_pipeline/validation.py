"""Validation for canonical records and generated scenario inputs."""

from __future__ import annotations

from collections.abc import Iterable

from src.data_pipeline.contracts import (
    CanonicalCharger,
    CanonicalConnectorType,
    CanonicalVehicle,
    ProvenanceType,
)
from src.domain import ScenarioConfig


class DataValidationError(ValueError):
    """Input data cannot safely cross the canonical/domain boundary."""


def validate_vehicle_catalog(vehicles: Iterable[CanonicalVehicle]) -> tuple[CanonicalVehicle, ...]:
    values = tuple(vehicles)
    ids = [(item.vehicle_model, item.variant) for item in values]
    if len(ids) != len(set(ids)):
        raise DataValidationError("vehicle catalog contains duplicate model/variant")
    for vehicle in values:
        if vehicle.provenance.provenance_type is ProvenanceType.PURE_SYNTHETIC:
            raise DataValidationError("vehicle catalog must not use pure synthetic provenance")
    return values


def validate_charger_catalog(chargers: Iterable[CanonicalCharger]) -> tuple[CanonicalCharger, ...]:
    values = tuple(chargers)
    ids = [item.charger_catalog_id for item in values]
    if len(ids) != len(set(ids)):
        raise DataValidationError("charger catalog contains duplicate ids")
    for charger in values:
        if charger.connector_type not in tuple(CanonicalConnectorType):
            raise DataValidationError("charger catalog contains an unknown connector")
    return values


def validate_scenario_config(config: ScenarioConfig) -> ScenarioConfig:
    station_ids = [station.id for station in config.stations]
    request_ids = [request.id for request in config.workload]
    if len(station_ids) != len(set(station_ids)):
        raise DataValidationError("scenario contains duplicate station ids")
    if len(request_ids) != len(set(request_ids)):
        raise DataValidationError("scenario contains duplicate request ids")
    for station in config.stations:
        charger_ids = [charger.id for charger in station.chargers]
        if len(charger_ids) != len(set(charger_ids)):
            raise DataValidationError("scenario contains duplicate charger ids")
        if station.site_power_cap_kw <= 0:
            raise DataValidationError("scenario site cap must be positive")
    for request in config.workload:
        if request.required_energy_kwh <= 0 or request.max_charge_power_kw <= 0:
            raise DataValidationError("scenario request energy and power must be positive")
        if request.arrival_minute > request.deadline_minute:
            raise DataValidationError("scenario request arrival exceeds deadline")
    for origin_id in {request.origin_id for request in config.workload}:
        for station in config.stations:
            try:
                config.travel_time_matrix.minutes_between(origin_id, station.id)
            except KeyError as error:
                raise DataValidationError("scenario travel matrix is incomplete") from error
    return config

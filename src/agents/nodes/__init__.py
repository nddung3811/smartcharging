"""Patchable facade for domain-organized agent node implementations."""

from __future__ import annotations

from decimal import Decimal
from functools import wraps
from importlib import import_module
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage

from src.agents.nodes import _shared
from src.agents.nodes._shared import _llm, _structured
from src.agents.nodes._shared import _manual_location_update as _shared_manual_location_update
from src.agents.schemas import (
    CancelChargingRequestExtraction,
    ChargingRequestExtraction,
    NearbyStationQueryExtraction,
    ScheduleQueryExtraction,
    SensitiveActionExtraction,
    StationInformationExtraction,
    StationResultSelection,
)
from src.agents.tools import (
    cancel_charging_request,
    find_nearby_charging_stations,
    get_active_charging_session,
    get_charging_schedule,
    get_realtime_station_information,
    list_updatable_charging_requests,
    list_user_vehicles,
    recommend_verified_charging_request,
    update_charging_request,
)
from src.services.geocoding import GeocodingService

_PATCHABLE_DEPENDENCIES = (
    "GeocodingService",
    "_llm",
    "_structured",
    "cancel_charging_request",
    "find_nearby_charging_stations",
    "get_active_charging_session",
    "get_charging_schedule",
    "get_realtime_station_information",
    "list_updatable_charging_requests",
    "list_user_vehicles",
    "recommend_verified_charging_request",
    "update_charging_request",
)


def _node_wrapper(module_name: str, node_name: str):
    module = import_module(f"src.agents.nodes.{module_name}")
    implementation = getattr(module, node_name)

    @wraps(implementation)
    async def call(*args: Any, **kwargs: Any) -> Any:
        facade = globals()
        for dependency in _PATCHABLE_DEPENDENCIES:
            if dependency in facade:
                setattr(module, dependency, facade[dependency])
        return await implementation(*args, **kwargs)

    call.__module__ = __name__
    return call


async def _manual_location_update(*args: Any, **kwargs: Any) -> Any:
    """Wrapper for tests/extensions that patch facade dependencies."""

    facade = globals()
    if "GeocodingService" in facade:
        setattr(_shared, "GeocodingService", facade["GeocodingService"])
    return await _shared_manual_location_update(*args, **kwargs)


action_response_node = _node_wrapper("responses", "action_response_node")
approve_action_node = _node_wrapper("approval", "approve_action_node")
ask_cancel_charging_request_information_node = _node_wrapper(
    "cancel_request", "ask_cancel_charging_request_information_node"
)
ask_charging_request_update_information_node = _node_wrapper(
    "update_request", "ask_charging_request_update_information_node"
)
ask_missing_information_node = _node_wrapper("charging_request", "ask_missing_information_node")
cancel_charging_request_node = _node_wrapper("cancel_request", "cancel_charging_request_node")
create_approval_request_node = _node_wrapper("approval", "create_approval_request_node")
create_charging_request_node = _node_wrapper("charging_request", "create_charging_request_node")
explain_schedule_node = _node_wrapper("schedule", "explain_schedule_node")
extract_charging_request_node = _node_wrapper("charging_request", "extract_charging_request_node")
extract_charging_request_update_node = _node_wrapper("update_request", "extract_charging_request_update_node")
extract_sensitive_action_node = _node_wrapper("approval", "extract_sensitive_action_node")
find_nearby_stations_node = _node_wrapper("station", "find_nearby_stations_node")
get_charging_schedule_node = _node_wrapper("schedule", "get_charging_schedule_node")
get_directions_node = _node_wrapper("station", "get_directions_node")
get_station_realtime_node = _node_wrapper("station", "get_station_realtime_node")
handle_error_node = _node_wrapper("responses", "handle_error_node")
list_user_vehicles_node = _node_wrapper("charging_request", "list_user_vehicles_node")
optimize_charging_request_node = _node_wrapper("schedule", "optimize_charging_request_node")
select_verified_offer_node = _node_wrapper("schedule", "select_verified_offer_node")
reject_action_node = _node_wrapper("approval", "reject_action_node")
request_approval_node = _node_wrapper("approval", "request_approval_node")
resolve_cancel_charging_request_node = _node_wrapper("cancel_request", "resolve_cancel_charging_request_node")
resolve_charging_request_update_node = _node_wrapper("update_request", "resolve_charging_request_update_node")
resolve_vehicle_node = _node_wrapper("charging_request", "resolve_vehicle_node")
update_charging_request_node = _node_wrapper("update_request", "update_charging_request_node")
validate_charging_request_update_node = _node_wrapper("update_request", "validate_charging_request_update_node")
validate_required_data_node = _node_wrapper("charging_request", "validate_required_data_node")

__all__ = [
    "AIMessage",
    "CancelChargingRequestExtraction",
    "ChargingRequestExtraction",
    "Decimal",
    "GeocodingService",
    "HumanMessage",
    "NearbyStationQueryExtraction",
    "ScheduleQueryExtraction",
    "SensitiveActionExtraction",
    "StationInformationExtraction",
    "StationResultSelection",
    "_llm",
    "_structured",
    "cancel_charging_request",
    "find_nearby_charging_stations",
    "get_active_charging_session",
    "get_charging_schedule",
    "get_realtime_station_information",
    "list_updatable_charging_requests",
    "list_user_vehicles",
    "recommend_verified_charging_request",
    "update_charging_request",
    "action_response_node",
    "approve_action_node",
    "ask_cancel_charging_request_information_node",
    "ask_charging_request_update_information_node",
    "ask_missing_information_node",
    "cancel_charging_request_node",
    "create_approval_request_node",
    "create_charging_request_node",
    "explain_schedule_node",
    "extract_charging_request_node",
    "extract_charging_request_update_node",
    "extract_sensitive_action_node",
    "find_nearby_stations_node",
    "get_charging_schedule_node",
    "get_directions_node",
    "get_station_realtime_node",
    "handle_error_node",
    "list_user_vehicles_node",
    "optimize_charging_request_node",
    "select_verified_offer_node",
    "reject_action_node",
    "request_approval_node",
    "resolve_cancel_charging_request_node",
    "resolve_charging_request_update_node",
    "resolve_vehicle_node",
    "update_charging_request_node",
    "validate_charging_request_update_node",
    "validate_required_data_node",
]

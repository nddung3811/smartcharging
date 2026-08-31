from src.agents.tools.approval import (
    approve_action,
    create_approval_request,
    reject_action,
)
from src.agents.tools.charging_request import (
    cancel_charging_request,
    create_charging_request,
    get_charging_request,
    list_updatable_charging_requests,
    update_charging_request,
)
from src.agents.tools.schedule import (
    get_charging_schedule,
    recommend_verified_charging_request,
)
from src.agents.tools.session import get_active_charging_session
from src.agents.tools.insights import (
    compare_verified_strategies,
    estimate_charging_quote,
    explain_verified_offer,
    summarize_charging_spend,
)
from src.agents.tools.station import (
    find_nearby_charging_stations,
    get_realtime_station_information,
)
from src.agents.tools.vehicle import get_vehicle, list_user_vehicles

ALL_TOOLS = [
    list_user_vehicles,
    get_vehicle,
    create_charging_request,
    get_charging_request,
    list_updatable_charging_requests,
    update_charging_request,
    recommend_verified_charging_request,
    get_charging_schedule,
    cancel_charging_request,
    get_active_charging_session,
    estimate_charging_quote,
    explain_verified_offer,
    compare_verified_strategies,
    summarize_charging_spend,
    find_nearby_charging_stations,
    get_realtime_station_information,
    create_approval_request,
    approve_action,
    reject_action,
]

__all__ = [
    "ALL_TOOLS",
    "approve_action",
    "cancel_charging_request",
    "create_approval_request",
    "create_charging_request",
    "get_active_charging_session",
    "estimate_charging_quote",
    "explain_verified_offer",
    "compare_verified_strategies",
    "summarize_charging_spend",
    "find_nearby_charging_stations",
    "get_realtime_station_information",
    "get_charging_request",
    "list_updatable_charging_requests",
    "get_charging_schedule",
    "get_vehicle",
    "list_user_vehicles",
    "recommend_verified_charging_request",
    "reject_action",
    "update_charging_request",
]

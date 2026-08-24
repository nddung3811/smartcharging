from langgraph.graph import END, START, StateGraph

from src.agents.nodes import (
    action_response_node,
    approve_action_node,
    ask_cancel_charging_request_information_node,
    ask_charging_request_update_information_node,
    ask_missing_information_node,
    cancel_charging_request_node,
    classify_intent_node,
    create_approval_request_node,
    create_charging_request_node,
    explain_schedule_node,
    extract_charging_request_node,
    extract_charging_request_update_node,
    extract_sensitive_action_node,
    find_nearby_stations_node,
    general_response_node,
    get_charging_schedule_node,
    get_directions_node,
    get_station_realtime_node,
    handle_error_node,
    list_user_vehicles_node,
    optimize_charging_request_node,
    reject_action_node,
    request_approval_node,
    resolve_cancel_charging_request_node,
    resolve_charging_request_update_node,
    resolve_vehicle_node,
    unknown_response_node,
    update_charging_request_node,
    validate_charging_request_update_node,
    validate_required_data_node,
)
from src.agents.routing import (
    route_after_action,
    route_after_approval_interrupt,
    route_after_cancel_resolution,
    route_after_create_request,
    route_after_extraction,
    route_after_get_schedule,
    route_after_intent,
    route_after_optimization,
    route_after_response,
    route_after_update_request,
    route_after_update_resolution,
    route_after_update_validation,
    route_after_validation,
    route_after_vehicle_resolution,
    route_from_entry,
    route_from_next_action,
)
from src.agents.state import AgentState


def build_graph() -> StateGraph:
    """Build the complete EV-charging workflow before runtime compilation."""

    graph = StateGraph(AgentState)

    graph.add_node("classify_intent", classify_intent_node)
    graph.add_node(
        "resolve_cancel_charging_request", resolve_cancel_charging_request_node
    )
    graph.add_node(
        "ask_cancel_charging_request_information",
        ask_cancel_charging_request_information_node,
    )
    graph.add_node("extract_charging_request", extract_charging_request_node)
    graph.add_node("extract_charging_request_update", extract_charging_request_update_node)
    graph.add_node("resolve_charging_request_update", resolve_charging_request_update_node)
    graph.add_node("validate_charging_request_update", validate_charging_request_update_node)
    graph.add_node(
        "ask_charging_request_update_information",
        ask_charging_request_update_information_node,
    )
    graph.add_node("resolve_vehicle", resolve_vehicle_node)
    graph.add_node("validate_required_data", validate_required_data_node)
    graph.add_node("ask_missing_information", ask_missing_information_node)
    graph.add_node("create_charging_request", create_charging_request_node)
    graph.add_node("update_charging_request", update_charging_request_node)
    graph.add_node("optimize_charging_request", optimize_charging_request_node)
    graph.add_node("get_charging_schedule", get_charging_schedule_node)
    graph.add_node("find_nearby_stations", find_nearby_stations_node)
    graph.add_node("get_station_realtime", get_station_realtime_node)
    graph.add_node("get_directions", get_directions_node)
    graph.add_node("list_user_vehicles", list_user_vehicles_node)
    graph.add_node("explain_schedule", explain_schedule_node)
    graph.add_node("cancel_charging_request", cancel_charging_request_node)
    graph.add_node("approve_action", approve_action_node)
    graph.add_node("reject_action", reject_action_node)
    graph.add_node("general_response", general_response_node)
    graph.add_node("unknown_response", unknown_response_node)
    graph.add_node("action_response", action_response_node)
    graph.add_node("handle_error", handle_error_node)
    graph.add_node("extract_sensitive_action", extract_sensitive_action_node)
    graph.add_node("create_approval_request", create_approval_request_node)
    graph.add_node("request_approval", request_approval_node)

    graph.add_conditional_edges(
        START,
        route_from_entry,
        {
            "classify_intent": "classify_intent",
            "create_approval_request": "create_approval_request",
        },
    )

    graph.add_conditional_edges(
        "classify_intent",
        route_after_intent,
        {
            "extract_charging_request": "extract_charging_request",
            "extract_charging_request_update": "extract_charging_request_update",
            "resolve_charging_request_update": "resolve_charging_request_update",
            "resolve_vehicle": "resolve_vehicle",
            "optimize_charging_request": "optimize_charging_request",
            "get_charging_schedule": "get_charging_schedule",
            "find_nearby_stations": "find_nearby_stations",
            "get_station_realtime": "get_station_realtime",
            "get_directions": "get_directions",
            "list_user_vehicles": "list_user_vehicles",
            "resolve_cancel_charging_request": "resolve_cancel_charging_request",
            "approve_action": "approve_action",
            "reject_action": "reject_action",
            "extract_sensitive_action": "extract_sensitive_action",
            "general_response": "general_response",
            "unknown_response": "unknown_response",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "resolve_cancel_charging_request",
        route_after_cancel_resolution,
        {
            "ask_cancel_charging_request_information": "ask_cancel_charging_request_information",
            "cancel_charging_request": "cancel_charging_request",
            "handle_error": "handle_error",
        },
    )
    graph.add_edge(
        "extract_charging_request_update", "resolve_charging_request_update"
    )
    graph.add_conditional_edges(
        "resolve_charging_request_update",
        route_after_update_resolution,
        {
            "validate_charging_request_update": "validate_charging_request_update",
            "ask_charging_request_update_information": "ask_charging_request_update_information",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "validate_charging_request_update",
        route_after_update_validation,
        {
            "update_charging_request": "update_charging_request",
            "ask_charging_request_update_information": "ask_charging_request_update_information",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "update_charging_request",
        route_after_update_request,
        {
            "optimize_charging_request": "optimize_charging_request",
            "create_approval_request": "create_approval_request",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "extract_charging_request",
        route_after_extraction,
        {
            "resolve_vehicle": "resolve_vehicle",
            "ask_missing_information": "ask_missing_information",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "resolve_vehicle",
        route_after_vehicle_resolution,
        {
            "validate_required_data": "validate_required_data",
            "ask_missing_information": "ask_missing_information",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "validate_required_data",
        route_after_validation,
        {
            "ask_missing_information": "ask_missing_information",
            "create_charging_request": "create_charging_request",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "create_charging_request",
        route_after_create_request,
        {
            "optimize_charging_request": "optimize_charging_request",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "optimize_charging_request",
        route_after_optimization,
        {
            "explain_schedule": "explain_schedule",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "get_charging_schedule",
        route_after_get_schedule,
        {
            "explain_schedule": "explain_schedule",
            "handle_error": "handle_error",
        },
    )

    action_routes = {
        "action_response": "action_response",
        "create_approval_request": "create_approval_request",
        "handle_error": "handle_error",
    }
    graph.add_conditional_edges(
        "cancel_charging_request", route_after_action, action_routes
    )
    graph.add_conditional_edges("approve_action", route_after_action, action_routes)
    graph.add_conditional_edges("reject_action", route_after_action, action_routes)

    graph.add_conditional_edges(
        "extract_sensitive_action",
        route_from_next_action,
        {
            "create_approval_request": "create_approval_request",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "create_approval_request",
        route_from_next_action,
        {
            "request_approval": "request_approval",
            "handle_error": "handle_error",
        },
    )
    graph.add_conditional_edges(
        "request_approval",
        route_after_approval_interrupt,
        {
            "approve_action": "approve_action",
            "reject_action": "reject_action",
            "handle_error": "handle_error",
        },
    )

    response_routes = {"handle_error": "handle_error", END: END}
    graph.add_conditional_edges(
        "ask_missing_information", route_after_response, response_routes
    )
    graph.add_conditional_edges(
        "ask_charging_request_update_information",
        route_after_response,
        response_routes,
    )
    graph.add_conditional_edges(
        "ask_cancel_charging_request_information",
        route_after_response,
        response_routes,
    )
    graph.add_conditional_edges("explain_schedule", route_after_response, response_routes)
    graph.add_conditional_edges("find_nearby_stations", route_after_response, response_routes)
    graph.add_conditional_edges("get_station_realtime", route_after_response, response_routes)
    graph.add_conditional_edges("get_directions", route_after_response, response_routes)
    graph.add_conditional_edges("general_response", route_after_response, response_routes)
    graph.add_conditional_edges("list_user_vehicles", route_after_response, response_routes)
    graph.add_edge("unknown_response", END)
    graph.add_edge("action_response", END)
    graph.add_edge("handle_error", END)

    return graph


workflow = build_graph()
agent = workflow.compile()

# Explicit alias for application code that prefers LangGraph terminology.
compiled_graph = agent

__all__ = ["agent", "build_graph", "compiled_graph", "workflow"]

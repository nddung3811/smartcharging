from __future__ import annotations

from typing import Final

from langgraph.graph import END

from src.agents.state import AgentState

HANDLE_ERROR: Final = "handle_error"


def _has_error(state: AgentState) -> bool:
    """Return whether the workflow must leave its happy path."""

    return bool(state.get("error_code") or state.get("error_message"))


def route_after_intent(state: AgentState) -> str:
    """Route from intent classification to the matching workflow."""

    if _has_error(state):
        return HANDLE_ERROR
    if "vehicle_id" in state.get("missing_fields", []):
        return "resolve_vehicle"

    routes = {
        "create_charging_request": "extract_charging_request",
        "optimize_charging_request": "optimize_charging_request",
        "view_charging_schedule": "get_charging_schedule",
        "list_user_vehicles": "list_user_vehicles",
        "cancel_charging_request": "cancel_charging_request",
        "approve_action": "approve_action",
        "reject_action": "reject_action",
        "request_sensitive_action": "extract_sensitive_action",
        "general_question": "general_response",
        "unknown": "unknown_response",
    }
    return routes.get(state.get("intent", "unknown"), "unknown_response")


def route_after_extraction(state: AgentState) -> str:
    """Resolve vehicle ownership after extracting charging-request data."""

    if _has_error(state):
        return HANDLE_ERROR
    return "resolve_vehicle"


def route_after_vehicle_resolution(state: AgentState) -> str:
    """Ask for a vehicle choice or continue validating required fields."""

    if _has_error(state):
        return HANDLE_ERROR
    if "vehicle_id" in state.get("missing_fields", []):
        return "ask_missing_information"
    return "validate_required_data"


def route_after_validation(state: AgentState) -> str:
    """Branch based on whether all orchestration-level fields are present."""

    if _has_error(state):
        return HANDLE_ERROR
    if state.get("missing_fields"):
        return "ask_missing_information"
    return "create_charging_request"


def route_after_create_request(state: AgentState) -> str:
    """Optimize a successfully created request or handle its tool error."""

    if _has_error(state) or state.get("charging_request_id") is None:
        return HANDLE_ERROR
    return "optimize_charging_request"


def route_after_optimization(state: AgentState) -> str:
    """Explain a successful optimization result."""

    if _has_error(state) or not state.get("optimization_result"):
        return HANDLE_ERROR
    return "explain_schedule"


def route_after_get_schedule(state: AgentState) -> str:
    """Explain schedule data after it has been loaded from the backend."""

    if _has_error(state) or not (
        state.get("tool_result") or state.get("optimization_result")
    ):
        return HANDLE_ERROR
    return "explain_schedule"


def route_after_action(state: AgentState) -> str:
    """Finish cancel/approval actions after success, otherwise handle errors."""

    if _has_error(state):
        return HANDLE_ERROR
    if state.get("next_action") == "create_approval_request":
        return "create_approval_request"
    result = state.get("tool_result")
    if not isinstance(result, dict) or result.get("ok") is not True:
        return HANDLE_ERROR
    return "action_response"


def route_after_approval_interrupt(state: AgentState) -> str:
    """Route a trusted decision returned by interrupt()."""

    if _has_error(state):
        return HANDLE_ERROR
    decision = state.get("approval_decision")
    if decision == "approve":
        return "approve_action"
    if decision == "reject":
        return "reject_action"
    return HANDLE_ERROR


def route_after_response(state: AgentState) -> str:
    """Send failed LLM response nodes through error handling before termination."""

    return HANDLE_ERROR if _has_error(state) else END


def route_from_next_action(state: AgentState) -> str:
    """Generic router for nodes that already set a trusted next_action value."""

    if _has_error(state):
        return HANDLE_ERROR

    next_action = state.get("next_action")
    allowed = {
        "resolve_vehicle",
        "validate_required_data",
        "ask_missing_information",
        "create_charging_request",
        "optimize_charging_request",
        "get_charging_schedule",
        "list_user_vehicles",
        "explain_schedule",
        "cancel_charging_request",
        "approve_action",
        "create_approval_request",
        "request_approval",
        "reject_action",
        "general_response",
        "unknown_response",
        "action_response",
        "handle_error",
        "wait_for_user",
        "end",
    }
    return next_action if next_action in allowed else HANDLE_ERROR


def route_to_end(state: AgentState) -> str:
    """Terminate after a response node has appended its final AI message."""

    del state
    return END


__all__ = [
    "route_after_action",
    "route_after_approval_interrupt",
    "route_after_create_request",
    "route_after_extraction",
    "route_after_get_schedule",
    "route_after_intent",
    "route_after_optimization",
    "route_after_response",
    "route_after_validation",
    "route_after_vehicle_resolution",
    "route_from_next_action",
    "route_to_end",
]

from __future__ import annotations

from typing import Final

from src.agents.state import NEXT_ACTIONS, AgentState, WorkflowOutcome

HANDLE_ERROR: Final = "handle_error"


def outcome_node(outcome: WorkflowOutcome):
    """Build a terminal subgraph node with a canonical workflow outcome."""

    def node(_: AgentState) -> dict[str, WorkflowOutcome]:
        return {"workflow_outcome": outcome}

    return node


def failure_or(state: AgentState, success: str) -> str:
    return "failed" if _has_error(state) else success


def route_from_entry(state: AgentState) -> str:
    """System events bypass the conversational planning boundary."""

    if state.get("trigger_source") == "system":
        return "create_approval_request"
    return "agent_planner"


def _has_error(state: AgentState) -> bool:
    """Return whether the workflow must leave its happy path."""

    return bool(state.get("error_code") or state.get("error_message"))


def route_after_extraction(state: AgentState) -> str:
    """Resolve vehicle ownership after extracting charging-request data."""

    if _has_error(state):
        return HANDLE_ERROR
    if state.get("next_action") == "ask_missing_information":
        return "ask_missing_information"
    return "resolve_vehicle"


def route_after_vehicle_resolution(state: AgentState) -> str:
    """Continue after validating the vehicle selected by the frontend."""

    if _has_error(state):
        return HANDLE_ERROR
    return "validate_required_data"


def route_after_validation(state: AgentState) -> str:
    """Branch based on whether all orchestration-level fields are present."""

    if _has_error(state):
        return HANDLE_ERROR
    if state.get("missing_fields"):
        return "ask_missing_information"
    return "create_charging_request"


def route_after_update_resolution(state: AgentState) -> str:
    if _has_error(state):
        return HANDLE_ERROR
    if "charging_request_id" in state.get("missing_fields", []):
        return "ask_charging_request_update_information"
    return "validate_charging_request_update"


def route_after_update_validation(state: AgentState) -> str:
    if _has_error(state):
        return HANDLE_ERROR
    if state.get("missing_fields"):
        return "ask_charging_request_update_information"
    return "update_charging_request"


def route_after_update_request(state: AgentState) -> str:
    if _has_error(state):
        return HANDLE_ERROR
    if state.get("next_action") == "create_approval_request":
        return "create_approval_request"
    return "optimize_charging_request" if state.get("next_action") == "optimize_charging_request" else HANDLE_ERROR


def route_after_cancel_resolution(state: AgentState) -> str:
    if _has_error(state):
        return HANDLE_ERROR
    if "charging_request_id" in state.get("missing_fields", []):
        return "ask_cancel_charging_request_information"
    if state.get("charging_request_id") is None:
        return HANDLE_ERROR
    return "cancel_charging_request"


def route_after_optimization(state: AgentState) -> str:
    """Explain a successful optimization result."""

    if _has_error(state) or not state.get("optimization_result"):
        return HANDLE_ERROR
    return "explain_schedule"


def route_after_get_schedule(state: AgentState) -> str:
    """Explain schedule data after it has been loaded from the backend."""

    if _has_error(state) or not state.get("schedule_result"):
        return HANDLE_ERROR
    return "explain_schedule"


def route_after_action(state: AgentState) -> str:
    """Finish cancel/approval actions after success, otherwise handle errors."""

    if _has_error(state):
        return HANDLE_ERROR
    if state.get("next_action") == "create_approval_request":
        return "create_approval_request"
    return "action_response" if state.get("next_action") == "action_response" else HANDLE_ERROR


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


def route_from_next_action(state: AgentState) -> str:
    """Generic router for nodes that already set a trusted next_action value."""

    if _has_error(state):
        return HANDLE_ERROR

    next_action = state.get("next_action")
    return next_action if next_action in NEXT_ACTIONS else HANDLE_ERROR


__all__ = [
    "failure_or",
    "outcome_node",
    "route_after_action",
    "route_after_approval_interrupt",
    "route_after_extraction",
    "route_after_get_schedule",
    "route_after_optimization",
    "route_after_cancel_resolution",
    "route_after_update_request",
    "route_after_update_resolution",
    "route_after_update_validation",
    "route_after_validation",
    "route_after_vehicle_resolution",
    "route_from_entry",
    "route_from_next_action",
]

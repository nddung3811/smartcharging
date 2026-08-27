"""Charging-request update workflow."""

from langgraph.graph import END, START, StateGraph

from src.agents.nodes.update_request import (
    ask_charging_request_update_information_node,
    extract_charging_request_update_node,
    resolve_charging_request_update_node,
    update_charging_request_node,
    validate_charging_request_update_node,
)
from src.agents.routing import (
    failure_or,
    outcome_node,
    route_after_update_request,
    route_after_update_resolution,
    route_after_update_validation,
)
from src.agents.state import AgentState


def _entry(state: AgentState) -> str:
    missing = state.get("missing_fields", [])
    return "resolve" if "charging_request_id" in missing else "extract"


def _after_update(state: AgentState) -> str:
    route = route_after_update_request(state)
    if route == "create_approval_request":
        return "requires_approval"
    return "updated" if route == "optimize_charging_request" else "failed"


def build_update_request_subgraph() -> StateGraph:
    graph = StateGraph(AgentState)
    graph.add_node("extract", extract_charging_request_update_node)
    graph.add_node("resolve", resolve_charging_request_update_node)
    graph.add_node("validate", validate_charging_request_update_node)
    graph.add_node("ask_missing", ask_charging_request_update_information_node)
    graph.add_node("update", update_charging_request_node)
    for outcome in ("updated", "needs_user_input", "requires_approval", "failed"):
        graph.add_node(outcome, outcome_node(outcome))

    graph.add_conditional_edges(START, _entry, {"extract": "extract", "resolve": "resolve"})
    graph.add_edge("extract", "resolve")
    graph.add_conditional_edges(
        "resolve",
        route_after_update_resolution,
        {
            "validate_charging_request_update": "validate",
            "ask_charging_request_update_information": "ask_missing",
            "handle_error": "failed",
        },
    )
    graph.add_conditional_edges(
        "validate",
        route_after_update_validation,
        {
            "update_charging_request": "update",
            "ask_charging_request_update_information": "ask_missing",
            "handle_error": "failed",
        },
    )
    graph.add_conditional_edges(
        "ask_missing",
        lambda state: failure_or(state, "needs_user_input"),
        {
            "needs_user_input": "needs_user_input",
            "failed": "failed",
        },
    )
    graph.add_conditional_edges(
        "update",
        _after_update,
        {
            "updated": "updated",
            "requires_approval": "requires_approval",
            "failed": "failed",
        },
    )
    for outcome in ("updated", "needs_user_input", "requires_approval", "failed"):
        graph.add_edge(outcome, END)
    return graph


__all__ = ["build_update_request_subgraph"]

"""Charging-request cancellation workflow."""

from langgraph.graph import END, START, StateGraph

from src.agents.nodes.cancel_request import (
    ask_cancel_charging_request_information_node,
    cancel_charging_request_node,
    resolve_cancel_charging_request_node,
)
from src.agents.routing import (
    failure_or,
    outcome_node,
    route_after_action,
    route_after_cancel_resolution,
)
from src.agents.state import AgentState


def _after_cancel(state: AgentState) -> str:
    route = route_after_action(state)
    if route == "create_approval_request":
        return "requires_approval"
    return "completed" if route == "action_response" else "failed"


def build_cancel_request_subgraph() -> StateGraph:
    graph = StateGraph(AgentState)
    graph.add_node("resolve", resolve_cancel_charging_request_node)
    graph.add_node("ask_missing", ask_cancel_charging_request_information_node)
    graph.add_node("cancel", cancel_charging_request_node)
    for outcome in ("completed", "needs_user_input", "requires_approval", "failed"):
        graph.add_node(outcome, outcome_node(outcome))
    graph.add_edge(START, "resolve")
    graph.add_conditional_edges(
        "resolve",
        route_after_cancel_resolution,
        {
            "ask_cancel_charging_request_information": "ask_missing",
            "cancel_charging_request": "cancel",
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
        "cancel",
        _after_cancel,
        {
            "completed": "completed",
            "requires_approval": "requires_approval",
            "failed": "failed",
        },
    )
    for outcome in ("completed", "needs_user_input", "requires_approval", "failed"):
        graph.add_edge(outcome, END)
    return graph


__all__ = ["build_cancel_request_subgraph"]

"""Create-charging-request workflow and its internal branching."""

from langgraph.graph import END, START, StateGraph

from src.agents.nodes.charging_request import (
    ask_missing_information_node,
    create_charging_request_node,
    extract_charging_request_node,
    resolve_vehicle_node,
    validate_required_data_node,
)
from src.agents.routing import (
    failure_or,
    outcome_node,
    route_after_extraction,
    route_after_validation,
    route_after_vehicle_resolution,
)
from src.agents.state import AgentState


def build_charging_request_subgraph() -> StateGraph:
    graph = StateGraph(AgentState)
    graph.add_node("extract", extract_charging_request_node)
    graph.add_node("resolve_vehicle", resolve_vehicle_node)
    graph.add_node("validate", validate_required_data_node)
    graph.add_node("ask_missing", ask_missing_information_node)
    graph.add_node("create", create_charging_request_node)
    graph.add_node("created", outcome_node("created"))
    graph.add_node("needs_user_input", outcome_node("needs_user_input"))
    graph.add_node("failed", outcome_node("failed"))

    graph.add_edge(START, "extract")
    graph.add_conditional_edges(
        "extract",
        route_after_extraction,
        {
            "resolve_vehicle": "resolve_vehicle",
            "ask_missing_information": "ask_missing",
            "handle_error": "failed",
        },
    )
    graph.add_conditional_edges(
        "resolve_vehicle",
        route_after_vehicle_resolution,
        {
            "validate_required_data": "validate",
            "ask_missing_information": "ask_missing",
            "handle_error": "failed",
        },
    )
    graph.add_conditional_edges(
        "validate",
        route_after_validation,
        {
            "ask_missing_information": "ask_missing",
            "create_charging_request": "create",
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
        "create",
        lambda state: failure_or(state, "created"),
        {
            "created": "created",
            "failed": "failed",
        },
    )
    graph.add_edge("created", END)
    graph.add_edge("needs_user_input", END)
    graph.add_edge("failed", END)
    return graph


__all__ = ["build_charging_request_subgraph"]

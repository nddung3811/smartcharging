"""Reusable HITL approval workflow, intentionally isolated from domain flows."""

from langgraph.graph import END, START, StateGraph

from src.agents.nodes.approval import (
    approve_action_node,
    reject_action_node,
    request_approval_node,
)
from src.agents.routing import outcome_node, route_after_action, route_after_approval_interrupt
from src.agents.state import AgentState


def build_approval_subgraph() -> StateGraph:
    graph = StateGraph(AgentState)
    graph.add_node("request", request_approval_node)
    graph.add_node("approve", approve_action_node)
    graph.add_node("reject", reject_action_node)
    graph.add_node("completed", outcome_node("completed"))
    graph.add_node("failed", outcome_node("failed"))
    graph.add_edge(START, "request")
    graph.add_conditional_edges(
        "request",
        route_after_approval_interrupt,
        {
            "approve_action": "approve",
            "reject_action": "reject",
            "handle_error": "failed",
        },
    )
    # The parent graph owns the single user-facing action response.  Keeping
    # response rendering outside this subgraph prevents duplicate AI messages.
    action_routes = {"action_response": "completed", "create_approval_request": "failed", "handle_error": "failed"}
    graph.add_conditional_edges("approve", route_after_action, action_routes)
    graph.add_conditional_edges("reject", route_after_action, action_routes)
    graph.add_edge("completed", END)
    graph.add_edge("failed", END)
    return graph


__all__ = ["build_approval_subgraph"]

"""Bounded tool-calling agent composed with deterministic business workflows."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from src.agents.flows import (
    build_approval_subgraph,
    build_cancel_request_subgraph,
    build_charging_request_subgraph,
    build_update_request_subgraph,
)
from src.agents.flows.station_assistance import build_station_assistance_subgraph
from src.agents.nodes.approval import create_approval_request_node, extract_sensitive_action_node
from src.agents.nodes.charging_request import list_user_vehicles_node
from src.agents.nodes.responses import action_response_node, handle_error_node
from src.agents.nodes.schedule import (
    explain_schedule_node,
    get_charging_schedule_node,
    optimize_charging_request_node,
    select_verified_offer_node,
)
from src.agents.nodes.station import (
    find_nearby_stations_node,
    get_directions_node,
    get_station_realtime_node,
)
from src.agents.nodes.insights import (
    compare_charging_strategies_node,
    estimate_charging_cost_node,
    explain_verified_offer_node,
    get_charging_spend_summary_node,
    get_live_session_status_node,
    get_vehicle_range_estimate_node,
)
from src.agents.planning import (
    agent_finalize_node,
    agent_planner_node,
    agent_policy_error_node,
    agent_policy_node,
    planner_route,
    policy_route,
)
from src.agents.routing import (
    route_after_get_schedule,
    route_after_optimization,
    route_from_entry,
    route_from_next_action,
)
from src.agents.state import AgentState


async def _planner_route(state: AgentState) -> str:
    """Keep Pydantic decision parsing on the async graph event loop."""

    return planner_route(state)


async def _policy_route(state: AgentState) -> str:
    return policy_route(state)


async def _agent_policy(state: AgentState) -> dict:
    return agent_policy_node(state)


async def _agent_finalize(state: AgentState) -> dict:
    return agent_finalize_node(state)


async def _agent_policy_error(state: AgentState) -> dict:
    return agent_policy_error_node(state)


async def _entry_route(state: AgentState) -> str:
    return route_from_entry(state)


async def _next_action_route(state: AgentState) -> str:
    return route_from_next_action(state)


async def _optimization_route(state: AgentState) -> str:
    return route_after_optimization(state)


async def _schedule_route(state: AgentState) -> str:
    return route_after_get_schedule(state)


def _workflow_outcome(state: AgentState) -> str:
    """Normalize child workflow outcomes for their deterministic parent."""

    outcome = state.get("workflow_outcome")
    if outcome in {"created", "updated"}:
        return "optimize_charging_request"
    if outcome == "requires_approval":
        return "create_approval_request"
    if outcome == "completed":
        return "action_response"
    if outcome in {"needs_user_input", "responded"}:
        return "end"
    return "handle_error"


def _capability_outcome(state: AgentState) -> str:
    """Return successful read capabilities to the planner for another decision."""

    if state.get("error_code") or state.get("error_message"):
        return "handle_error"
    if state.get("next_action") == "wait_for_user":
        return "end"
    return "agent_planner"


def _station_assistance_outcome(state: AgentState) -> str:
    outcome = state.get("workflow_outcome")
    if outcome == "responded":
        return "agent_planner"
    if outcome == "needs_user_input":
        return "end"
    return "handle_error"


def _charging_outcome(state: AgentState) -> str:
    outcome = state.get("workflow_outcome")
    if outcome == "created":
        return "optimize_charging_request"
    if outcome == "needs_user_input":
        return "end"
    return "handle_error"


def _update_outcome(state: AgentState) -> str:
    outcome = state.get("workflow_outcome")
    if outcome == "updated":
        return "optimize_charging_request"
    if outcome == "requires_approval":
        return "create_approval_request"
    if outcome == "needs_user_input":
        return "end"
    return "handle_error"


def _cancel_outcome(state: AgentState) -> str:
    outcome = state.get("workflow_outcome")
    if outcome == "completed":
        return "action_response"
    if outcome == "requires_approval":
        return "create_approval_request"
    if outcome == "needs_user_input":
        return "end"
    return "handle_error"


def _action_response_outcome(state: AgentState) -> str:
    if (
        state.get("trigger_source") != "system"
        and state.get("active_capability") == "cancel_charging_request"
        and state.get("approval_request_id") is None
    ):
        return "agent_planner"
    return "end"


async def _workflow_outcome_route(state: AgentState) -> str:
    return _workflow_outcome(state)


async def _capability_outcome_route(state: AgentState) -> str:
    return _capability_outcome(state)


async def _station_assistance_outcome_route(state: AgentState) -> str:
    return _station_assistance_outcome(state)


async def _charging_outcome_route(state: AgentState) -> str:
    return _charging_outcome(state)


async def _update_outcome_route(state: AgentState) -> str:
    return _update_outcome(state)


async def _cancel_outcome_route(state: AgentState) -> str:
    return _cancel_outcome(state)


async def _action_response_outcome_route(state: AgentState) -> str:
    return _action_response_outcome(state)


def build_graph() -> StateGraph:
    graph = StateGraph(AgentState)

    # Reasoning boundary: typed proposal -> deterministic policy -> capability.
    graph.add_node("agent_planner", agent_planner_node)
    graph.add_node("agent_policy", _agent_policy)
    graph.add_node("agent_finalize", _agent_finalize)
    graph.add_node("agent_policy_error", _agent_policy_error)

    # Coarse-grained application capabilities. Mutation internals remain fixed
    # workflows so the model cannot select validation or service-layer steps.
    graph.add_node("charging_request_flow", build_charging_request_subgraph().compile())
    graph.add_node("update_request_flow", build_update_request_subgraph().compile())
    graph.add_node("cancel_request_flow", build_cancel_request_subgraph().compile())
    graph.add_node("station_assistance_flow", build_station_assistance_subgraph().compile())
    graph.add_node("approval_flow", build_approval_subgraph().compile())
    graph.add_node("create_approval_request", create_approval_request_node)
    graph.add_node("extract_sensitive_action", extract_sensitive_action_node)
    graph.add_node("optimize_charging_request", optimize_charging_request_node)
    graph.add_node("select_verified_offer", select_verified_offer_node)
    graph.add_node("get_charging_schedule", get_charging_schedule_node)
    graph.add_node("find_nearby_stations", find_nearby_stations_node)
    graph.add_node("get_station_realtime", get_station_realtime_node)
    graph.add_node("get_directions", get_directions_node)
    graph.add_node("list_user_vehicles", list_user_vehicles_node)
    graph.add_node("estimate_charging_cost", estimate_charging_cost_node)
    graph.add_node("explain_verified_offer", explain_verified_offer_node)
    graph.add_node("compare_charging_strategies", compare_charging_strategies_node)
    graph.add_node("get_live_session_status", get_live_session_status_node)
    graph.add_node("get_charging_spend_summary", get_charging_spend_summary_node)
    graph.add_node("get_vehicle_range_estimate", get_vehicle_range_estimate_node)
    graph.add_node("explain_schedule", explain_schedule_node)
    graph.add_node("action_response", action_response_node)
    graph.add_node("handle_error", handle_error_node)

    graph.add_conditional_edges(
        START,
        _entry_route,
        {
            "agent_planner": "agent_planner",
            "create_approval_request": "create_approval_request",
        },
    )
    graph.add_conditional_edges(
        "agent_planner",
        _planner_route,
        {
            "policy": "agent_policy",
            "finalize": "agent_finalize",
            "policy_error": "agent_policy_error",
        },
    )
    graph.add_conditional_edges(
        "agent_policy",
        _policy_route,
        {
            "list_user_vehicles": "list_user_vehicles",
            "create_charging_request": "charging_request_flow",
            "update_charging_request": "update_request_flow",
            "optimize_charging_request": "optimize_charging_request",
            "select_verified_offer": "select_verified_offer",
            "view_charging_schedule": "get_charging_schedule",
            "find_nearby_stations": "find_nearby_stations",
            "get_station_realtime": "get_station_realtime",
            "get_directions": "get_directions",
            "station_assistance": "station_assistance_flow",
            "cancel_charging_request": "cancel_request_flow",
            "request_sensitive_action": "extract_sensitive_action",
            "estimate_charging_cost": "estimate_charging_cost",
            "explain_verified_offer": "explain_verified_offer",
            "compare_charging_strategies": "compare_charging_strategies",
            "get_live_session_status": "get_live_session_status",
            "get_charging_spend_summary": "get_charging_spend_summary",
            "get_vehicle_range_estimate": "get_vehicle_range_estimate",
            "policy_error": "agent_policy_error",
        },
    )

    graph.add_conditional_edges(
        "charging_request_flow",
        _charging_outcome_route,
        {
            "optimize_charging_request": "optimize_charging_request",
            "handle_error": "handle_error",
            "end": END,
        },
    )
    graph.add_conditional_edges(
        "update_request_flow",
        _update_outcome_route,
        {
            "optimize_charging_request": "optimize_charging_request",
            "create_approval_request": "create_approval_request",
            "handle_error": "handle_error",
            "end": END,
        },
    )
    graph.add_conditional_edges(
        "cancel_request_flow",
        _cancel_outcome_route,
        {
            "action_response": "action_response",
            "create_approval_request": "create_approval_request",
            "handle_error": "handle_error",
            "end": END,
        },
    )
    graph.add_conditional_edges(
        "station_assistance_flow",
        _station_assistance_outcome_route,
        {"agent_planner": "agent_planner", "handle_error": "handle_error", "end": END},
    )

    graph.add_conditional_edges(
        "extract_sensitive_action",
        _next_action_route,
        {
            "create_approval_request": "create_approval_request",
            "handle_error": "handle_error",
            "wait_for_user": END,
        },
    )
    graph.add_conditional_edges(
        "create_approval_request",
        _next_action_route,
        {"request_approval": "approval_flow", "handle_error": "handle_error"},
    )
    graph.add_conditional_edges(
        "approval_flow",
        _workflow_outcome_route,
        {"action_response": "action_response", "handle_error": "handle_error", "end": END},
    )

    graph.add_conditional_edges(
        "optimize_charging_request",
        _optimization_route,
        {"explain_schedule": "explain_schedule", "handle_error": "handle_error"},
    )
    graph.add_conditional_edges(
        "get_charging_schedule",
        _schedule_route,
        {"explain_schedule": "explain_schedule", "handle_error": "handle_error"},
    )
    graph.add_edge("select_verified_offer", END)

    # A successful observation returns to the planner, enabling multi-tool
    # requests without a special compound-request classifier or workflow.
    for node in (
        "explain_schedule",
        "find_nearby_stations",
        "get_station_realtime",
        "get_directions",
        "list_user_vehicles",
        "estimate_charging_cost",
        "explain_verified_offer",
        "compare_charging_strategies",
        "get_live_session_status",
        "get_charging_spend_summary",
        "get_vehicle_range_estimate",
    ):
        graph.add_conditional_edges(
            node,
            _capability_outcome_route,
            {"agent_planner": "agent_planner", "handle_error": "handle_error", "end": END},
        )

    graph.add_edge("agent_finalize", END)
    graph.add_edge("agent_policy_error", END)
    graph.add_conditional_edges(
        "action_response",
        _action_response_outcome_route,
        {"agent_planner": "agent_planner", "end": END},
    )
    graph.add_edge("handle_error", END)
    return graph


workflow = build_graph()
agent = workflow.compile()

__all__ = ["agent", "build_graph", "workflow"]

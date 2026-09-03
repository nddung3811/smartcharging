from src.agents.flows import (
    build_approval_subgraph,
    build_cancel_request_subgraph,
    build_charging_request_subgraph,
    build_update_request_subgraph,
)
from src.agents.graph import _action_response_outcome, agent
from src.agents.routing import route_from_entry
from src.agents.state import AgentState


def test_agent_compiles_bounded_planner_and_complete_charging_flow() -> None:
    nodes = set(agent.get_graph().nodes)

    assert {
        "agent_planner",
        "agent_policy",
        "agent_finalize",
        "charging_request_flow",
        "optimize_charging_request",
        "select_verified_offer",
        "explain_schedule",
    } <= nodes
    assert "classify_intent" not in nodes
    flow_nodes = set(build_charging_request_subgraph().compile().get_graph().nodes)
    assert {"extract", "resolve_vehicle", "validate", "ask_missing", "create"} <= flow_nodes


def test_agent_compiles_station_capabilities_without_intent_router() -> None:
    nodes = set(agent.get_graph().nodes)

    assert {
        "find_nearby_stations",
        "get_station_realtime",
        "get_directions",
        "station_assistance_flow",
    } <= nodes


def test_agent_compiles_read_only_insight_capabilities() -> None:
    nodes = set(agent.get_graph().nodes)
    assert {
        "estimate_charging_cost",
        "explain_verified_offer",
        "compare_charging_strategies",
        "get_live_session_status",
        "get_charging_spend_summary",
        "get_vehicle_range_estimate",
    } <= nodes


def test_agent_compiles_in_place_update_branch() -> None:
    nodes = set(agent.get_graph().nodes)

    assert "update_request_flow" in nodes
    flow_nodes = set(build_update_request_subgraph().compile().get_graph().nodes)
    assert {"extract", "resolve", "validate", "ask_missing", "update"} <= flow_nodes


def test_agent_compiles_cancel_resolution_branch() -> None:
    nodes = set(agent.get_graph().nodes)

    assert "cancel_request_flow" in nodes
    flow_nodes = set(build_cancel_request_subgraph().compile().get_graph().nodes)
    assert {"resolve", "ask_missing", "cancel"} <= flow_nodes


def test_agent_compiles_hitl_as_isolated_deterministic_flow() -> None:
    nodes = set(agent.get_graph().nodes)

    assert {"create_approval_request", "approval_flow"} <= nodes
    flow_nodes = set(build_approval_subgraph().compile().get_graph().nodes)
    assert {"request", "approve", "reject", "completed"} <= flow_nodes
    assert "response" not in flow_nodes
    assert "messages" in AgentState.__annotations__
    assert "awaiting_approval" in AgentState.__annotations__


def test_system_event_bypasses_conversational_planner() -> None:
    assert route_from_entry({"trigger_source": "system"}) == "create_approval_request"
    assert route_from_entry({"trigger_source": "user"}) == "agent_planner"


def test_ordinary_cancel_can_return_to_planner_but_approval_finishes() -> None:
    assert (
        _action_response_outcome({"trigger_source": "user", "active_capability": "cancel_charging_request"})
        == "agent_planner"
    )
    assert (
        _action_response_outcome(
            {
                "trigger_source": "user",
                "active_capability": "cancel_charging_request",
                "approval_request_id": "pending",
            }
        )
        == "end"
    )

from src.agents.graph import agent
from src.agents.routing import route_after_intent, route_from_entry
from src.agents.state import AgentState


def test_agent_compiles_complete_charging_flow() -> None:
    nodes = set(agent.get_graph().nodes)

    assert {
        "classify_intent",
        "extract_charging_request",
        "resolve_vehicle",
        "validate_required_data",
        "create_charging_request",
        "optimize_charging_request",
        "explain_schedule",
    } <= nodes


def test_agent_compiles_station_discovery_branches() -> None:
    nodes = set(agent.get_graph().nodes)

    assert {"find_nearby_stations", "get_station_realtime", "get_directions"} <= nodes
    assert route_after_intent({"intent": "find_nearby_stations"}) == "find_nearby_stations"
    assert route_after_intent({"intent": "get_station_realtime"}) == "get_station_realtime"
    assert route_after_intent({"intent": "get_directions"}) == "get_directions"


def test_agent_compiles_in_place_update_branch() -> None:
    nodes = set(agent.get_graph().nodes)

    assert {
        "extract_charging_request_update",
        "resolve_charging_request_update",
        "validate_charging_request_update",
        "ask_charging_request_update_information",
        "update_charging_request",
    } <= nodes


def test_agent_compiles_cancel_resolution_branch() -> None:
    nodes = set(agent.get_graph().nodes)

    assert {
        "resolve_cancel_charging_request",
        "ask_cancel_charging_request_information",
        "cancel_charging_request",
    } <= nodes


def test_agent_compiles_hitl_flow() -> None:
    nodes = set(agent.get_graph().nodes)

    assert {
        "create_approval_request",
        "request_approval",
        "approve_action",
        "reject_action",
    } <= nodes
    assert "messages" in AgentState.__annotations__
    assert "awaiting_approval" in AgentState.__annotations__


def test_system_event_bypasses_natural_language_classification() -> None:
    assert route_from_entry({"trigger_source": "system"}) == "create_approval_request"
    assert route_from_entry({"trigger_source": "user"}) == "classify_intent"


def test_missing_vehicle_follow_up_resumes_vehicle_resolution() -> None:
    assert (
        route_after_intent({"intent": "create_charging_request", "missing_fields": ["vehicle_id"]}) == "resolve_vehicle"
    )


def test_missing_soc_follow_up_resumes_request_extraction() -> None:
    assert (
        route_after_intent({"intent": "request_sensitive_action", "missing_fields": ["current_soc"]})
        == "extract_sensitive_action"
    )


def test_update_follow_up_keeps_request_selection_branch() -> None:
    assert (
        route_after_intent(
            {
                "intent": "update_charging_request",
                "missing_fields": ["charging_request_id"],
            }
        )
        == "resolve_charging_request_update"
    )

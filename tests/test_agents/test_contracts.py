import pytest
from langchain_core.messages import HumanMessage
from pydantic import ValidationError

from src.agents.dialogue import clarification_update, dialogue_frame
from src.agents.nodes._shared import _tool_error
from src.agents.routing import route_after_action, route_after_update_request, route_from_entry
from src.agents.schemas import validate_pending_action
from src.agents.state import (
    WORKFLOW_RESET_DEFAULTS,
    WORKFLOW_RESET_GROUPS,
    reset_workflow_state,
)


def test_pending_action_is_discriminated_and_rejects_missing_power() -> None:
    with pytest.raises(ValidationError):
        validate_pending_action(
            {
                "action_type": "reduce_power",
                "charging_session_id": "session",
                "reason": "overload",
                "proposed_value": {},
            }
        )


def test_tool_failure_always_populates_canonical_error_state() -> None:
    state = _tool_error({"ok": False}, "fallback")
    assert state is not None
    assert state["error_code"] == "tool_error"
    assert state["error_message"] == "fallback"
    assert state["next_action"] == "handle_error"


def test_workflow_reset_uses_fresh_containers_and_preserves_long_lived_context() -> None:
    state = {"charging_request_id": "request", "current_location": {"latitude": 1}}
    first = reset_workflow_state(state, preserve_request_id=True)
    second = reset_workflow_state(state)
    assert first["charging_request_id"] == "request"
    assert second["charging_request_id"] is None
    assert "current_location" not in WORKFLOW_RESET_DEFAULTS
    assert set(WORKFLOW_RESET_GROUPS) == {"domain", "approval", "clarification", "error", "presentation"}
    assert second["preferred_station_id"] is None
    assert first["extracted_data"] is not second["extracted_data"]


def test_dialogue_frame_factory_preserves_base_and_normalizes_lists() -> None:
    frame = dialogue_frame(
        "get_directions",
        awaiting="station_selection",
        expected_fields=("station_query",),
        base={"resolved_station_source": "conversation"},
    )
    assert frame == {
        "active_workflow": "get_directions",
        "awaiting": "station_selection",
        "expected_fields": ["station_query"],
        "resolved_station_source": "conversation",
    }


def test_clarification_budget_allows_next_answer_to_be_parsed_first() -> None:
    state = {
        "clarification_attempts": {"target_soc": 2},
        "dialogue_frame": {
            "active_workflow": "create_charging_request",
            "awaiting": "charging_fields",
            "expected_fields": ["target_soc"],
        },
    }
    update = clarification_update(state, ["target_soc"], "Mục tiêu?")
    assert update["clarification_exhausted"] is True
    assert update["dialogue_frame"]["active_workflow"] == "create_charging_request"
    assert (
        route_from_entry(
            {
                "clarification_exhausted": True,
                "messages": [HumanMessage(content="vẫn không biết")],
            }
        )
        == "agent_planner"
    )
    assert (
        route_from_entry(
            {
                "clarification_exhausted": True,
                "messages": [HumanMessage(content="bắt đầu lại")],
            }
        )
        == "agent_planner"
    )
    fallback = clarification_update(
        {"clarification_exhausted": True, "clarification_attempts": {"target_soc": 3}},
        ["target_soc"],
        "This must be ignored",
    )
    assert fallback["clarification_exhausted"] is True
    assert "This must be ignored" not in fallback["message"]


def test_clarification_exhaustion_does_not_leak_to_a_different_field() -> None:
    update = clarification_update(
        {
            "clarification_attempts": {"current_soc": 3},
            "clarification_exhausted": True,
            "dialogue_frame": {
                "active_workflow": "create_charging_request",
                "awaiting": "charging_fields",
                "expected_fields": ["current_soc"],
            },
        },
        ["departure_time"],
        "Bạn muốn lấy xe lúc nào?",
    )

    assert update["clarification_exhausted"] is False
    assert update["clarification_attempts"]["departure_time"] == 0
    assert update["message"] == "Bạn muốn lấy xe lúc nào?"


def test_action_routers_use_canonical_error_state_and_declared_postcondition() -> None:
    assert route_after_action({"next_action": "action_response"}) == "action_response"
    assert route_after_action({"next_action": "action_response", "error_code": "conflict"}) == "handle_error"
    assert route_after_update_request({"next_action": "optimize_charging_request"}) == "optimize_charging_request"

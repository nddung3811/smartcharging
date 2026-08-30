"""Checkpoint-safe agent contracts, state shape, and workflow lifecycle."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Optional, TypedDict
from uuid import UUID

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

NextAction = Literal[
    "resolve_vehicle",
    "resolve_charging_request_update",
    "resolve_cancel_charging_request",
    "validate_required_data",
    "ask_missing_information",
    "create_charging_request",
    "update_charging_request",
    "optimize_charging_request",
    "get_charging_schedule",
    "find_nearby_stations",
    "get_station_realtime",
    "get_directions",
    "list_user_vehicles",
    "explain_schedule",
    "cancel_charging_request",
    "approve_action",
    "create_approval_request",
    "request_approval",
    "reject_action",
    "action_response",
    "handle_error",
    "wait_for_user",
    "validate_charging_request_update",
    "ask_charging_request_update_information",
    "ask_cancel_charging_request_information",
    "end",
]

AwaitingInputKind = Literal[
    "capability_selection",
    "charging_fields",
    "charging_preference",
    "vehicle_selection_for_optimize",
    "request_selection_for_update",
    "request_selection_for_cancel",
    "station_selection",
    "session_selection_for_action",
    "location",
    "vehicle_selection",
]

PolicyErrorCode = Literal[
    "invalid_tool_proposal",
    "system_tool_call_forbidden",
    "tool_budget_exhausted",
    "unsupported_arguments",
    "missing_required_argument",
    "duplicate_tool_call",
]


class AgentPolicyError(TypedDict, total=False):
    code: PolicyErrorCode
    message: str
    tool_name: str
    arguments: list[str]


StationConstraintStrength = Literal["required", "preferred"]


class DialogueFrame(TypedDict, total=False):
    active_workflow: str
    awaiting: AwaitingInputKind
    expected_fields: list[str]
    resolved_station_source: str


class StationConstraint(TypedDict):
    station_id: UUID
    strength: StationConstraintStrength


MissingField = Literal[
    "capability",
    "vehicle_id",
    "current_soc",
    "target_soc",
    "departure_time",
    "charging_preference",
    "charging_request_id",
    "update_fields",
    "current_location_text",
    "location_confirmation",
    "station_query",
    "charging_session_id",
    "vehicle_ordinal",
    "offer_ordinal",
    "date_from",
    "date_to",
]

WorkflowOutcome = Literal[
    "completed",
    "created",
    "updated",
    "needs_user_input",
    "requires_approval",
    "failed",
    "responded",
]

SensitiveActionType = Literal[
    "reduce_power",
    "pause_charging",
    "stop_charging",
    "reschedule",
]


class PendingActionPayload(TypedDict, total=False):
    action_type: SensitiveActionType
    charging_session_id: str
    reason: str
    proposed_value: dict[str, Any]
    current_power_kw: str
    station_id: str
    expires_at: str
    cancel_schedule: bool


class ToolResultPayload(TypedDict, total=False):
    ok: bool
    data: Any
    error: dict[str, Any]


class ExtractedDataPayload(TypedDict, total=False):
    vehicle_id: UUID
    station_id: UUID
    preferred_station_id: UUID
    station_query: str
    charging_request_id: UUID
    charging_schedule_id: UUID
    current_soc: int
    target_soc: int
    departure_time: datetime
    charge_immediately: bool
    station_constraint: StationConstraint


NEXT_ACTIONS: frozenset[str] = frozenset(NextAction.__args__)


class AgentState(TypedDict, total=False):
    # Conversation
    messages: Annotated[list[BaseMessage], add_messages]

    # Authenticated user context
    user_id: UUID
    user_role: str
    trigger_source: str
    event_type: Optional[str]
    trigger_context: Optional[dict[str, Any]]
    current_location: Optional[dict[str, Any]]
    preferred_station_id: Optional[UUID]
    selected_station_id: Optional[UUID]
    max_search_radius_km: Optional[float]
    selected_vehicle_id: Optional[UUID]
    location_permission_denied: bool
    pending_location_confirmation: Optional[dict[str, Any]]
    location_search_hint: Optional[dict[str, Any]]
    pending_station_candidates: list[dict[str, Any]]
    sensitive_action_draft: Optional[dict[str, Any]]

    # Current domain resources involved in the workflow
    vehicle_id: Optional[UUID]
    charging_request_id: Optional[UUID]
    charging_schedule_id: Optional[UUID]
    charging_session_id: Optional[UUID]
    approval_request_id: Optional[UUID]
    pending_action: Optional[PendingActionPayload]
    approval_decision: Optional[str]
    approval_response_note: Optional[str]
    awaiting_approval: bool

    # Structured information extracted from conversation
    extracted_data: ExtractedDataPayload
    missing_fields: list[MissingField]
    clarification_attempts: dict[MissingField, int]
    clarification_exhausted: bool
    validation_message: Optional[str]

    # Results returned by backend/service tools
    tool_result: Optional[ToolResultPayload]
    optimization_result: Optional[dict[str, Any]]
    schedule_result: Optional[dict[str, Any]]
    map_station_ids: list[str]
    map_station_focus_id: Optional[str]
    map_presentation: Optional[str]
    verified_offers: list[dict[str, Any]]

    # Human-in-the-loop
    approval_required: bool

    # Error state
    error_code: Optional[str]
    error_message: Optional[str]
    retryable: bool

    # Internal workflow routing
    next_action: Optional[NextAction]
    workflow_outcome: Optional[WorkflowOutcome]
    dialogue_frame: Optional[DialogueFrame]

    # Bounded tool-calling planner. The model proposes only typed public
    # capabilities; deterministic policy and workflows own execution.
    agent_decision: dict[str, Any]
    agent_turn_key: str
    agent_is_new_turn: bool
    active_capability: Optional[str]
    agent_tool_steps: int
    agent_tool_history: list[str]
    agent_policy_error: Optional[AgentPolicyError]
    planned_tool_arguments: dict[str, Any]
    create_request_idempotency_key: Optional[str]


# Long-lived authenticated/user context is deliberately absent. Every
# workflow-scoped field belongs to exactly one reset group.
WORKFLOW_RESET_GROUPS: dict[str, dict[str, Any]] = {
    "domain": {
        "extracted_data": {},
        "missing_fields": [],
        "tool_result": None,
        "optimization_result": None,
        "schedule_result": None,
        "vehicle_id": None,
        "charging_request_id": None,
        "charging_schedule_id": None,
        "charging_session_id": None,
        "selected_station_id": None,
        "preferred_station_id": None,
        "workflow_outcome": None,
        "dialogue_frame": None,
        "pending_station_candidates": [],
        "sensitive_action_draft": None,
        "create_request_idempotency_key": None,
    },
    "approval": {
        "approval_request_id": None,
        "pending_action": None,
        "approval_decision": None,
        "approval_response_note": None,
        "awaiting_approval": False,
    },
    "clarification": {
        "clarification_attempts": {},
        "clarification_exhausted": False,
        "validation_message": None,
    },
    "error": {
        "error_code": None,
        "error_message": None,
        "retryable": False,
    },
    "presentation": {
        "map_station_ids": [],
        "map_station_focus_id": None,
        "map_presentation": None,
        "verified_offers": [],
    },
}

WORKFLOW_RESET_DEFAULTS: dict[str, Any] = {
    key: value for group in WORKFLOW_RESET_GROUPS.values() for key, value in group.items()
}


def reset_workflow_state(
    state: AgentState,
    *,
    preserve_request_id: bool = False,
) -> dict[str, Any]:
    """Return fresh containers and explicit values for a new workflow."""

    update = {
        key: value.copy() if isinstance(value, (dict, list)) else value
        for key, value in WORKFLOW_RESET_DEFAULTS.items()
    }
    if preserve_request_id and state.get("charging_request_id") is not None:
        update["charging_request_id"] = state["charging_request_id"]
    return update


__all__ = [
    "AgentPolicyError",
    "AgentState",
    "AwaitingInputKind",
    "DialogueFrame",
    "ExtractedDataPayload",
    "MissingField",
    "NEXT_ACTIONS",
    "NextAction",
    "PendingActionPayload",
    "PolicyErrorCode",
    "SensitiveActionType",
    "StationConstraint",
    "StationConstraintStrength",
    "ToolResultPayload",
    "WORKFLOW_RESET_DEFAULTS",
    "WORKFLOW_RESET_GROUPS",
    "WorkflowOutcome",
    "reset_workflow_state",
]

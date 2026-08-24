from typing import Annotated, Any, Optional, TypedDict
from uuid import UUID

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

from src.agents.schemas import AgentIntent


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

    # Intent detected by the agent
    intent: AgentIntent

    # Current domain resources involved in the workflow
    vehicle_id: Optional[UUID]
    charging_request_id: Optional[UUID]
    charging_schedule_id: Optional[UUID]
    charging_session_id: Optional[UUID]
    approval_request_id: Optional[UUID]
    pending_action: Optional[dict[str, Any]]
    approval_decision: Optional[str]
    approval_response_note: Optional[str]
    awaiting_approval: bool

    # Structured information extracted from conversation
    extracted_data: dict[str, Any]
    missing_fields: list[str]
    vehicle_options: list[dict[str, Any]]
    validation_message: Optional[str]

    # Results returned by backend/service tools
    tool_result: Optional[dict[str, Any]]
    optimization_result: Optional[dict[str, Any]]
    map_station_ids: list[str]
    map_station_focus_id: Optional[str]
    verified_offers: list[dict[str, Any]]

    # Human-in-the-loop
    approval_required: bool

    # Error state
    error_code: Optional[str]
    error_message: Optional[str]
    retryable: bool

    # Internal workflow routing
    next_action: Optional[str]

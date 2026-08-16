from typing import Annotated, Any, TypedDict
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

    # Intent detected by the agent
    intent: AgentIntent

    # Current domain resources involved in the workflow
    vehicle_id: UUID | None
    charging_request_id: UUID | None
    charging_schedule_id: UUID | None
    charging_session_id: UUID | None
    approval_request_id: UUID | None
    pending_action: dict[str, Any] | None
    approval_decision: str | None
    approval_response_note: str | None
    awaiting_approval: bool

    # Structured information extracted from conversation
    extracted_data: dict[str, Any]
    missing_fields: list[str]

    # Results returned by backend/service tools
    tool_result: dict[str, Any] | None
    optimization_result: dict[str, Any] | None

    # Human-in-the-loop
    approval_required: bool

    # Error state
    error_code: str | None
    error_message: str | None
    retryable: bool

    # Internal workflow routing
    next_action: str | None

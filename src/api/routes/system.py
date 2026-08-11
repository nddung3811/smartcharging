import uuid
from typing import Any

from fastapi import APIRouter, Request
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from pydantic import BaseModel, Field, field_validator, model_validator

from src.agents.schemas import ApprovalResume
from src.api.deps import CurrentUser, DatabaseSession
from src.db.models.conversation import MessageRole
from src.models.schemas.conversation import (
    ConversationCreate,
    ConversationMessageCreate,
)
from src.repositories.approval_request import ApprovalRequestRepository
from src.services.base import BusinessRuleError
from src.services.conversation import ConversationService

router = APIRouter(tags=["System"])


class ChatRequest(BaseModel):
    message: str | None = Field(default=None, min_length=1, max_length=10_000)
    conversation_id: uuid.UUID | None = None
    resume: ApprovalResume | None = None

    @field_validator("message")
    @classmethod
    def reject_blank_message(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("message must not be blank")
        return value

    @model_validator(mode="after")
    def validate_turn_type(self) -> "ChatRequest":
        if (self.message is None) == (self.resume is None):
            raise ValueError("Provide exactly one of message or resume")
        if self.resume is not None and self.conversation_id is None:
            raise ValueError("conversation_id is required when resuming approval")
        return self


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    answer: str
    message_id: int
    metadata: dict[str, Any] = Field(default_factory=dict)


@router.get("/status")
async def api_status() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    request: Request,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> ChatResponse:
    """Run one persisted agent turn for the authenticated conversation."""

    service = ConversationService(db)
    if payload.conversation_id is None:
        conversation = await service.create(
            current_user.id,
            ConversationCreate(title=_conversation_title(payload.message or "Approval")),
        )
    else:
        conversation = await service.get_for_user(
            payload.conversation_id, current_user.id
        )

    graph = request.app.state.agent_graph
    config = {
        "configurable": {
            "thread_id": str(conversation.id),
            "db": db,
            "llm": request.app.state.agent_llm,
        }
    }
    if payload.resume is None:
        snapshot = await graph.aget_state(config)
        if snapshot.values.get("awaiting_approval"):
            raise BusinessRuleError(
                "Conversation is awaiting approval; send a resume decision"
            )

    user_content = payload.message or (
        "Đồng ý" if payload.resume and payload.resume.decision == "approve" else "Từ chối"
    )
    await service.append_message(
        conversation.id,
        current_user.id,
        ConversationMessageCreate(role=MessageRole.USER, content=user_content),
    )
    await db.commit()

    try:
        if payload.resume is not None:
            snapshot = await graph.aget_state(config)
            approval_id = snapshot.values.get("approval_request_id")
            if approval_id is None or not snapshot.values.get("awaiting_approval"):
                raise BusinessRuleError("Conversation is not awaiting approval")
            pending = await ApprovalRequestRepository(db).get_pending_by_id_for_user(
                uuid.UUID(str(approval_id)), current_user.id
            )
            if pending is None:
                raise BusinessRuleError("Pending approval request not found")
            graph_input: Any = Command(resume=payload.resume.model_dump())
        else:
            graph_input = {
                "messages": [HumanMessage(content=payload.message or "")],
                "user_id": current_user.id,
                "user_role": current_user.role.value,
            }
        result = await graph.ainvoke(graph_input, config=config)
        answer = _agent_answer(result)
        assistant_message = await service.append_message(
            conversation.id,
            current_user.id,
            ConversationMessageCreate(
                role=MessageRole.ASSISTANT,
                content=answer,
                message_metadata={
                    "intent": result.get("intent"),
                    "charging_request_id": _stringify(
                        result.get("charging_request_id")
                    ),
                    "charging_schedule_id": _stringify(
                        result.get("charging_schedule_id")
                    ),
                },
            ),
            internal=True,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return ChatResponse(
        conversation_id=conversation.id,
        answer=answer,
        message_id=assistant_message.id,
        metadata={
            "intent": result.get("intent"),
            "thread_id": str(conversation.id),
        },
    )


def _conversation_title(message: str) -> str:
    normalized = " ".join(message.split())
    return normalized[:100]


def _last_ai_message(messages: list[Any]) -> str:
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            content = message.content
            if isinstance(content, str) and content.strip():
                return content
    raise BusinessRuleError("Agent did not return a response")


def _agent_answer(result: dict[str, Any]) -> str:
    interrupts = result.get("__interrupt__", ())
    if interrupts:
        value = getattr(interrupts[0], "value", {})
        if isinstance(value, dict):
            return str(value.get("message", "Hành động đang chờ bạn phê duyệt."))
    return _last_ai_message(result.get("messages", []))


def _stringify(value: Any) -> str | None:
    return str(value) if value is not None else None


__all__ = ["ChatRequest", "ChatResponse", "api_status", "chat", "router"]

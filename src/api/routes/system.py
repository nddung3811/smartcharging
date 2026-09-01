import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from pydantic import BaseModel, Field, field_validator, model_validator

from src.agents.schemas import ApprovalResume
from src.api.deps import CurrentUser, DatabaseSession
from src.core.database import AsyncSessionLocal
from src.db.models.conversation import MessageRole
from src.repositories.approval_request import ApprovalRequestRepository
from src.schemas.conversation import (
    ConversationCreate,
    ConversationMessageCreate,
)
from src.services.base import BusinessRuleError
from src.services.conversation import ConversationService
from src.services.speech_to_text import (
    ALLOWED_CONTENT_TYPES,
    SPEECH_TO_TEXT_MAX_BYTES,
    SpeechToTextError,
    SpeechToTextUnavailableError,
    create_realtime_client_secret,
    transcribe,
)
from src.streaming.chat import stream_chat_events

router = APIRouter(tags=["System"])


class CurrentLocation(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    # A point picked manually on the map has no browser accuracy reading.
    accuracy_m: float | None = Field(default=None, ge=0, le=50_000)
    observed_at: datetime


class ChatRequest(BaseModel):
    message: str | None = Field(default=None, min_length=1, max_length=10_000)
    conversation_id: uuid.UUID | None = None
    resume: ApprovalResume | None = None
    current_location: CurrentLocation | None = None
    preferred_station_id: uuid.UUID | None = None
    selected_vehicle_id: uuid.UUID | None = None
    location_permission_denied: bool = False
    max_search_radius_km: float | None = Field(default=None, gt=0, le=200)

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


def _message_graph_input(payload: ChatRequest, current_user: Any) -> dict[str, Any]:
    """Build a graph update without erasing checkpointed optional context."""

    graph_input: dict[str, Any] = {
        "messages": [HumanMessage(content=payload.message or "")],
        "user_id": current_user.id,
        "user_role": current_user.role.value,
        "location_permission_denied": payload.location_permission_denied,
    }
    if payload.preferred_station_id is not None:
        graph_input["preferred_station_id"] = payload.preferred_station_id
    if payload.selected_vehicle_id is not None:
        graph_input["selected_vehicle_id"] = payload.selected_vehicle_id
    if payload.max_search_radius_km is not None:
        graph_input["max_search_radius_km"] = payload.max_search_radius_km
    if payload.current_location is not None:
        graph_input["current_location"] = payload.current_location.model_dump()
    elif payload.location_permission_denied:
        # Revoking/denying permission must not silently reuse an older browser
        # location from this conversation.
        graph_input["current_location"] = None
    return graph_input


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
            graph_input = _message_graph_input(payload, current_user)
        result = await graph.ainvoke(graph_input, config=config)
        answer = _agent_answer(result)
        assistant_message = await service.append_message(
            conversation.id,
            current_user.id,
            ConversationMessageCreate(
                role=MessageRole.ASSISTANT,
                content=answer,
                message_metadata={
                    "capability": result.get("active_capability"),
                    "charging_request_id": _stringify(
                        result.get("charging_request_id")
                    ),
                    "charging_schedule_id": _stringify(
                        result.get("charging_schedule_id")
                    ),
                    "station_ids": result.get("map_station_ids") or [],
                    "station_focus_id": result.get("map_station_focus_id"),
                    "map_presentation": result.get("map_presentation"),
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
            "capability": result.get("active_capability"),
            "thread_id": str(conversation.id),
            "station_ids": result.get("map_station_ids") or [],
            "station_focus_id": result.get("map_station_focus_id"),
            "map_presentation": result.get("map_presentation"),
        },
    )


class TranscriptionResponse(BaseModel):
    text: str


class RealtimeTranscriptionTokenResponse(BaseModel):
    token: str


@router.post(
    "/chat/transcribe/realtime", response_model=RealtimeTranscriptionTokenResponse
)
async def create_realtime_transcription(
    current_user: CurrentUser,
) -> RealtimeTranscriptionTokenResponse:
    """Mint a short-lived token whose transcription settings stay server-owned."""

    try:
        token = await create_realtime_client_secret(current_user.id)
    except SpeechToTextUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SpeechToTextError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return RealtimeTranscriptionTokenResponse(token=token)


@router.post("/chat/transcribe", response_model=TranscriptionResponse)
async def transcribe_speech(
    current_user: CurrentUser,
    audio: UploadFile = File(..., description="Đoạn ghi âm ngắn của người dùng"),
) -> TranscriptionResponse:
    """Chuyển giọng nói thành chữ để điền vào ô nhập của khung chat.

    Hiểu được câu trộn tiếng Việt với tiếng Anh. Chỉ trả về văn bản; người dùng
    tự đọc lại rồi mới gửi, nên một câu nghe nhầm không thể tự kích hoạt thao
    tác nào trong hệ thống.
    """

    content_type = (audio.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Định dạng âm thanh không được hỗ trợ",
        )

    # Đọc có giới hạn: đọc trọn file rồi mới kiểm tra kích thước nghĩa là một
    # file khổng lồ đã kịp nằm hết trong bộ nhớ.
    limit = SPEECH_TO_TEXT_MAX_BYTES
    payload = await audio.read(limit + 1)
    if len(payload) > limit:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Đoạn ghi âm quá dài, hãy nói ngắn gọn hơn",
        )

    try:
        text = await transcribe(payload, audio.filename or "audio.webm", content_type)
    except SpeechToTextUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except SpeechToTextError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
        ) from exc
    return TranscriptionResponse(text=text)


@router.post(
    "/chat/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": (
                "SSE events: stream_start, token, node_update, "
                "approval_required, message_end, error"
            ),
        }
    },
)
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> StreamingResponse:
    """Stream one authenticated agent turn using Server-Sent Events.

    Approval decisions are still sent as a separate POST using ``resume``;
    an ``approval_required`` event terminates the current stream.
    """

    conversation, config, graph_input = await _prepare_chat_turn(
        payload=payload,
        request=request,
        db=db,
        current_user=current_user,
    )

    async def events():
        # A StreamingResponse outlives FastAPI's request-scoped dependencies.
        # Keep a dedicated session alive for the complete LangGraph turn so
        # tools cannot inherit a session already finalized by dependency cleanup.
        async with AsyncSessionLocal() as stream_db:
            stream_config = {
                **config,
                "configurable": {
                    **config["configurable"],
                    "db": stream_db,
                },
            }
            async for event in stream_chat_events(
                request=request,
                graph=request.app.state.agent_graph,
                graph_input=graph_input,
                config=stream_config,
                conversation_id=conversation.id,
                user_id=current_user.id,
                db=stream_db,
            ):
                yield event

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/chat/{conversation_id}/pending-approval")
async def pending_chat_approval(
    conversation_id: uuid.UUID,
    request: Request,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> dict[str, Any]:
    """Restore the inline HITL card when a conversation is reopened."""

    await ConversationService(db).get_for_user(conversation_id, current_user.id)
    config = {
        "configurable": {
            "thread_id": str(conversation_id),
            "db": db,
            "llm": request.app.state.agent_llm,
        }
    }
    snapshot = await request.app.state.agent_graph.aget_state(config)
    approval_id = snapshot.values.get("approval_request_id")
    if approval_id is None or not snapshot.values.get("awaiting_approval"):
        return {"approval": None}
    pending = await ApprovalRequestRepository(db).get_pending_by_id_for_user(
        uuid.UUID(str(approval_id)), current_user.id
    )
    if pending is None:
        return {"approval": None}
    return {
        "approval": {
            "approval_request_id": str(pending.id),
            "conversation_id": str(conversation_id),
            "action": pending.action_type.value,
            "message": pending.reason,
            "status": None,
        }
    }


async def _prepare_chat_turn(
    *,
    payload: ChatRequest,
    request: Request,
    db: DatabaseSession,
    current_user: Any,
) -> tuple[Any, dict[str, Any], Any]:
    """Validate ownership/HITL and persist input before opening an SSE stream."""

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
    snapshot = await graph.aget_state(config)
    if payload.resume is None:
        if snapshot.values.get("awaiting_approval"):
            raise BusinessRuleError(
                "Conversation is awaiting approval; send a resume decision"
            )
        graph_input: Any = _message_graph_input(payload, current_user)
    else:
        approval_id = snapshot.values.get("approval_request_id")
        if approval_id is None or not snapshot.values.get("awaiting_approval"):
            raise BusinessRuleError("Conversation is not awaiting approval")
        pending = await ApprovalRequestRepository(db).get_pending_by_id_for_user(
            uuid.UUID(str(approval_id)), current_user.id
        )
        if pending is None:
            raise BusinessRuleError("Pending approval request not found")
        graph_input = Command(resume=payload.resume.model_dump())

    user_content = payload.message or (
        "Đồng ý"
        if payload.resume and payload.resume.decision == "approve"
        else "Từ chối"
    )
    await service.append_message(
        conversation.id,
        current_user.id,
        ConversationMessageCreate(role=MessageRole.USER, content=user_content),
    )
    await db.commit()
    return conversation, config, graph_input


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


__all__ = [
    "ChatRequest",
    "ChatResponse",
    "api_status",
    "chat",
    "chat_stream",
    "router",
]

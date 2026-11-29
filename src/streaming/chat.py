import asyncio
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import Request
from langchain_core.messages import AIMessage, AIMessageChunk
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.dialogue import public_missing_fields
from src.db.models.conversation import MessageRole
from src.schemas.conversation import ConversationMessageCreate
from src.services.base import BusinessRuleError
from src.services.conversation import ConversationService
from src.streaming.events import encode_sse, extract_text_content

logger = logging.getLogger(__name__)
STREAM_TURN_TIMEOUT_SECONDS = 120.0


async def _bounded_parts(parts):
    """Bound provider iteration even when no new chunks arrive."""
    deadline = asyncio.get_running_loop().time() + STREAM_TURN_TIMEOUT_SECONDS
    try:
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError("Chat turn exceeded its time budget")
            try:
                yield await asyncio.wait_for(anext(parts), timeout=remaining)
            except StopAsyncIteration:
                return
    finally:
        await parts.aclose()

# Only these nodes produce text intended for the user. The structured planner
# is deliberately absent; only its validated final-answer node is public.
PUBLIC_STREAMING_NODES = frozenset(
    {
        "agent_finalize",
        "ask_missing_information",
        "ask_charging_request_update_information",
        "ask_cancel_charging_request_information",
        "handle_error",
    }
)

PUBLIC_PROGRESS_NODES = frozenset(
    {
        "agent_policy",
        "charging_request_flow",
        "update_request_flow",
        "cancel_request_flow",
        "station_assistance_flow",
        "resolve_vehicle",
        "resolve_charging_request_update",
        "resolve_cancel_charging_request",
        "validate_required_data",
        "create_charging_request",
        "update_charging_request",
        "optimize_charging_request",
        "get_charging_schedule",
        "create_approval_request",
        "approve_action",
        "reject_action",
    }
)


async def stream_chat_events(
    *,
    request: Request,
    graph: Any,
    graph_input: Any,
    config: dict[str, Any],
    conversation_id: uuid.UUID,
    user_id: uuid.UUID,
    db: AsyncSession,
) -> AsyncGenerator[str]:
    """Adapt safe LangGraph stream parts to the public SSE contract."""

    started_at = time.monotonic()
    thread_id = str(conversation_id)
    logger.info("chat_stream_started conversation_id=%s", conversation_id)
    yield encode_sse(
        "stream_start",
        {"conversation_id": thread_id, "thread_id": thread_id},
    )

    interrupted = False
    try:
        async for part in _bounded_parts(graph.astream(
            graph_input,
            config=config,
            stream_mode=["messages", "updates"],
            version="v2",
        )):
            if await request.is_disconnected():
                logger.info("chat_stream_disconnected conversation_id=%s", conversation_id)
                return

            event_type, data = _stream_part(part)
            if event_type == "messages":
                token = _public_token(data)
                if token:
                    yield encode_sse("token", {"text": token})
                continue

            if event_type != "updates" or not isinstance(data, dict):
                continue
            if data.get("__interrupt__"):
                interrupted = True
                continue
            for node_name in data:
                if node_name in PUBLIC_PROGRESS_NODES:
                    yield encode_sse(
                        "node_update",
                        {"node": node_name, "status": "completed"},
                    )

        snapshot = await graph.aget_state(config)
        state = snapshot.values
        interrupts = tuple(
            interrupt
            for task in getattr(snapshot, "tasks", ())
            for interrupt in getattr(task, "interrupts", ())
        )
        if interrupted or interrupts or state.get("awaiting_approval"):
            payload = _approval_payload(state, interrupts)
            approval_message = await ConversationService(db).append_message(
                conversation_id,
                user_id,
                ConversationMessageCreate(
                    role=MessageRole.ASSISTANT,
                    content=payload["message"],
                    message_metadata={
                        "capability": _stringify(state.get("active_capability")),
                        "approval_request_id": payload["approval_request_id"],
                    },
                ),
                internal=True,
            )
            await db.commit()
            payload["message_id"] = str(approval_message.id)
            logger.info("chat_stream_interrupted conversation_id=%s", conversation_id)
            yield encode_sse("approval_required", payload)
            return

        answer = _last_ai_message(state.get("messages", []))
        assistant_message = await ConversationService(db).append_message(
            conversation_id,
            user_id,
            ConversationMessageCreate(
                role=MessageRole.ASSISTANT,
                content=answer,
                message_metadata={
                    "capability": _stringify(state.get("active_capability")),
                    "charging_request_id": _stringify(
                        state.get("charging_request_id")
                    ),
                    "charging_schedule_id": _stringify(
                        state.get("charging_schedule_id")
                    ),
                    "station_ids": state.get("map_station_ids") or [],
                    "station_focus_id": state.get("map_station_focus_id"),
                    "map_presentation": state.get("map_presentation"),
                    "verified_offers": state.get("verified_offers") or [],
                    "missing_fields": public_missing_fields(state),
                },
            ),
            internal=True,
        )
        await db.commit()
        yield encode_sse(
            "message_end",
            {
                "conversation_id": thread_id,
                "message_id": str(assistant_message.id),
                "status": "completed",
                "message": answer,
                "charging_request_id": _stringify(state.get("charging_request_id")),
                "charging_schedule_id": _stringify(state.get("charging_schedule_id")),
                "station_ids": state.get("map_station_ids") or [],
                "station_focus_id": state.get("map_station_focus_id"),
                "map_presentation": state.get("map_presentation"),
                "verified_offers": state.get("verified_offers") or [],
                "missing_fields": public_missing_fields(state),
            },
        )
        logger.info(
            "chat_stream_completed conversation_id=%s duration_ms=%d",
            conversation_id,
            int((time.monotonic() - started_at) * 1000),
        )
    except Exception:
        await db.rollback()
        logger.exception("chat_stream_failed conversation_id=%s", conversation_id)
        if not await request.is_disconnected():
            yield encode_sse(
                "error",
                {
                    "code": "CHAT_STREAM_ERROR",
                    "message": "Không thể hoàn tất phản hồi. Vui lòng thử lại.",
                },
            )


def _stream_part(part: Any) -> tuple[str | None, Any]:
    if isinstance(part, dict):
        return part.get("type"), part.get("data")
    return None, None


def _public_token(data: Any) -> str:
    if not isinstance(data, (tuple, list)) or len(data) != 2:
        return ""
    chunk, metadata = data
    # LangGraph may emit the final full AIMessage after all incremental chunks.
    # Streaming it would duplicate the response already rendered by the client.
    if not isinstance(chunk, AIMessageChunk):
        return ""
    if not isinstance(metadata, dict):
        return ""
    if metadata.get("langgraph_node") not in PUBLIC_STREAMING_NODES:
        return ""
    return extract_text_content(getattr(chunk, "content", None))


def _approval_payload(state: dict[str, Any], interrupts: tuple[Any, ...]) -> dict[str, Any]:
    interrupt_value: dict[str, Any] = {}
    if interrupts:
        value = getattr(interrupts[0], "value", {})
        if isinstance(value, dict):
            interrupt_value = value

    action = state.get("pending_action") or interrupt_value.get("action") or {}
    return {
        "approval_request_id": _stringify(state.get("approval_request_id")),
        "action": action.get("action_type") if isinstance(action, dict) else None,
        "message": str(
            interrupt_value.get(
                "message", "Hành động này cần bạn phê duyệt trước khi thực hiện."
            )
        ),
    }


def _last_ai_message(messages: list[Any]) -> str:
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            content = extract_text_content(message.content)
            if content.strip():
                return content
    raise BusinessRuleError("Agent did not return a response")


def _stringify(value: Any) -> str | None:
    return str(value) if value is not None else None


__all__ = [
    "PUBLIC_PROGRESS_NODES",
    "PUBLIC_STREAMING_NODES",
    "stream_chat_events",
]

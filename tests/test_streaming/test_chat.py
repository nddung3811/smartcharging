import asyncio
import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk

from src.streaming.chat import stream_chat_events


@pytest.mark.asyncio
async def test_stalled_provider_times_out_and_closes(monkeypatch):
    from src.streaming.chat import _bounded_parts

    monkeypatch.setattr("src.streaming.chat.STREAM_TURN_TIMEOUT_SECONDS", 0.01)
    closed = asyncio.Event()

    async def stalled():
        try:
            await asyncio.Event().wait()
            yield None
        finally:
            closed.set()

    with pytest.raises(TimeoutError):
        async for _ in _bounded_parts(stalled()):
            pass
    assert closed.is_set()


class FakeRequest:
    async def is_disconnected(self) -> bool:
        return False


class FakeGraph:
    def __init__(self, parts, state, *, error=None):
        self.parts = parts
        self.snapshot = SimpleNamespace(values=state, tasks=())
        self.error = error

    async def astream(self, *args, **kwargs):
        del args, kwargs
        for part in self.parts:
            yield part
        if self.error:
            raise self.error

    async def aget_state(self, config):
        del config
        return self.snapshot


def parse_events(chunks: list[str]) -> list[tuple[str, dict]]:
    events = []
    for chunk in chunks:
        lines = chunk.strip().splitlines()
        events.append((lines[0].removeprefix("event: "), json.loads(lines[1][6:])))
    return events


async def collect(graph, monkeypatch):
    message = SimpleNamespace(id=17)
    append_message = AsyncMock(return_value=message)
    monkeypatch.setattr(
        "src.streaming.chat.ConversationService.append_message", append_message
    )
    db = SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock())
    chunks = [
        chunk
        async for chunk in stream_chat_events(
            request=FakeRequest(),
            graph=graph,
            graph_input={},
            config={"configurable": {"thread_id": "thread"}},
            conversation_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            db=db,
        )
    ]
    return parse_events(chunks), append_message, db


@pytest.mark.asyncio
async def test_stream_filters_internal_tokens_and_persists_once(monkeypatch) -> None:
    graph = FakeGraph(
        [
            {
                "type": "messages",
                "data": (
                    AIMessageChunk(content='{"kind":"tool_call"}'),
                    {"langgraph_node": "agent_planner"},
                ),
            },
            {
                "type": "messages",
                "data": (
                    AIMessageChunk(content="Xin "),
                    {"langgraph_node": "agent_finalize"},
                ),
            },
            {
                "type": "messages",
                "data": (
                    AIMessageChunk(content="chào"),
                    {"langgraph_node": "agent_finalize"},
                ),
            },
            {
                "type": "messages",
                "data": (
                    AIMessage(content="Xin chào"),
                    {"langgraph_node": "agent_finalize"},
                ),
            },
            {
                "type": "updates",
                "data": {"optimize_charging_request": {"private": "state"}},
            },
        ],
        {
            "messages": [AIMessage(content="Xin chào")],
            "agent_decision": {"kind": "final_answer", "message": "Xin chào"},
            "awaiting_approval": False,
            "next_action": "wait_for_user",
            "dialogue_frame": {
                "awaiting": "charging_fields",
                "expected_fields": ["current_soc", "station_query", "target_soc"],
            },
        },
    )

    events, append_message, db = await collect(graph, monkeypatch)
    names = [name for name, _ in events]

    assert names == [
        "stream_start",
        "token",
        "token",
        "node_update",
        "message_end",
    ]
    assert "".join(data["text"] for name, data in events if name == "token") == (
        "Xin chào"
    )
    assert "tool_call" not in "".join(chunk for chunk in map(str, events))
    assert append_message.await_count == 1
    persisted = append_message.await_args.args[2]
    assert persisted.message_metadata["missing_fields"] == [
        "current_soc",
        "target_soc",
    ]
    assert events[-1][1]["missing_fields"] == ["current_soc", "target_soc"]
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_completed_turn_does_not_publish_stale_missing_fields(monkeypatch) -> None:
    graph = FakeGraph(
        [],
        {
            "messages": [AIMessage(content="Đây là các phương án phù hợp.")],
            "awaiting_approval": False,
            "next_action": "end",
            "dialogue_frame": {
                "awaiting": "charging_fields",
                "expected_fields": ["current_soc", "target_soc"],
            },
            "verified_offers": [{"id": "offer-1"}],
        },
    )

    events, append_message, _ = await collect(graph, monkeypatch)

    persisted = append_message.await_args.args[2]
    assert persisted.message_metadata["missing_fields"] == []
    assert events[-1][0] == "message_end"
    assert events[-1][1]["missing_fields"] == []


@pytest.mark.asyncio
async def test_interrupt_emits_approval_and_not_message_end(monkeypatch) -> None:
    approval_id = uuid.uuid4()
    graph = FakeGraph(
        [{"type": "updates", "data": {"__interrupt__": [object()]}}],
        {
            "awaiting_approval": True,
            "approval_request_id": approval_id,
            "pending_action": {"action_type": "pause", "secret": "hidden"},
        },
    )

    events, append_message, db = await collect(graph, monkeypatch)
    names = [name for name, _ in events]

    assert names == ["stream_start", "approval_required"]
    assert events[-1][1]["approval_request_id"] == str(approval_id)
    assert events[-1][1]["action"] == "pause"
    assert "secret" not in str(events[-1][1])
    append_message.assert_awaited_once()
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_runtime_error_becomes_safe_sse_error(monkeypatch) -> None:
    graph = FakeGraph([], {}, error=RuntimeError("database password leaked"))

    events, append_message, db = await collect(graph, monkeypatch)

    assert [name for name, _ in events] == ["stream_start", "error"]
    assert events[-1][1]["code"] == "CHAT_STREAM_ERROR"
    assert "password" not in events[-1][1]["message"]
    append_message.assert_not_awaited()
    db.rollback.assert_awaited_once()

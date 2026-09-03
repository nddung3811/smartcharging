"""Checkpoint-safe dialogue frames and bounded clarification policy."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from src.agents.state import AgentState, AwaitingInputKind, DialogueFrame

CLARIFICATION_SOFT_LIMIT = 3
CLARIFICATION_FALLBACK_MESSAGE = (
    "Mình vẫn chưa xác định được thông tin cần thiết. Bạn có thể nhập lại theo "
    "đúng ví dụ, chọn trực tiếp trên giao diện, hoặc nói “bắt đầu lại”."
)
PUBLIC_CHARGING_FIELDS = {
    "vehicle_id",
    "current_soc",
    "target_soc",
    "departure_time",
    "charging_preference",
}


def public_missing_fields(state: AgentState) -> list[str]:
    """Trả về các field tạo yêu cầu sạc công khai đang chờ người dùng bổ sung."""

    if state.get("next_action") != "wait_for_user":
        return []
    frame = state.get("dialogue_frame") or {}
    if frame.get("awaiting") not in {"charging_fields", "charging_preference"}:
        return []
    expected = frame.get("expected_fields") or []
    return [field for field in expected if field in PUBLIC_CHARGING_FIELDS]


def dialogue_frame(
    active_workflow: str,
    *,
    awaiting: AwaitingInputKind | None = None,
    expected_fields: Sequence[str] = (),
    base: DialogueFrame | None = None,
) -> DialogueFrame:
    frame: dict[str, Any] = dict(base or {})
    frame["active_workflow"] = active_workflow
    if awaiting is not None:
        frame["awaiting"] = awaiting
    if expected_fields or awaiting is not None:
        frame["expected_fields"] = list(expected_fields)
    return frame  # type: ignore[return-value]


def clarification_update(
    state: AgentState,
    missing_fields: Sequence[str],
    message: str,
) -> dict[str, Any]:
    attempts = dict(state.get("clarification_attempts", {}))
    frame = state.get("dialogue_frame") or {}
    # The initial question is not a failed answer. Increment only when the
    # previous turn explicitly awaited the same unresolved fields.
    previously_expected = set(frame.get("expected_fields", []))
    for field in missing_fields:
        if field in previously_expected:
            attempts[field] = attempts.get(field, 0) + 1
        else:
            attempts.setdefault(field, 0)
    highest = max((attempts[field] for field in missing_fields), default=0)
    if highest >= CLARIFICATION_SOFT_LIMIT:
        message = CLARIFICATION_FALLBACK_MESSAGE
    return {
        "clarification_attempts": attempts,
        "clarification_exhausted": highest >= CLARIFICATION_SOFT_LIMIT,
        "dialogue_frame": dialogue_frame(
            str(state.get("active_capability") or frame.get("active_workflow") or ""),
            awaiting=_awaiting_kind(missing_fields),
            expected_fields=missing_fields,
            base=frame,
        ),
        "message": message,
    }


def _awaiting_kind(missing_fields: Sequence[str]) -> AwaitingInputKind:
    fields = set(missing_fields)
    if "capability" in fields:
        return "capability_selection"
    if fields == {"charging_preference"} or fields == {"departure_time"}:
        return "charging_preference"
    if "station_query" in fields:
        return "station_selection"
    if fields.intersection({"current_location_text", "location_confirmation"}):
        return "location"
    if "charging_request_id" in fields:
        return "request_selection_for_update"
    if "charging_session_id" in fields:
        return "session_selection_for_action"
    return "charging_fields"


__all__ = [
    "CLARIFICATION_FALLBACK_MESSAGE",
    "CLARIFICATION_SOFT_LIMIT",
    "PUBLIC_CHARGING_FIELDS",
    "clarification_update",
    "dialogue_frame",
    "public_missing_fields",
]

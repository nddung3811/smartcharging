"""Small runtime helpers shared by multiple agent-node domains."""

import json
import logging
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional, Protocol, TypeVar, cast

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.dialogue import clarification_update
from src.agents.state import AgentState
from src.core.timezone import ensure_app_timezone, local_now
from src.services.geocoding import GeocodingService

logger = logging.getLogger(__name__)


LOCATION_CONFIRM_YES = {
    "đúng",
    "dung",
    "đúng rồi",
    "dung roi",
    "vâng",
    "vang",
    "có",
    "co",
    "chính xác",
    "chinh xac",
    "ok",
    "okay",
}

LOCATION_CONFIRM_NO = {
    "không",
    "khong",
    "không đúng",
    "khong dung",
    "sai",
    "chưa đúng",
    "chua dung",
}


def _canonical_requests_by_vehicle(
    candidates: Sequence[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    """Return one newest, still-useful request per vehicle."""

    now = datetime.now().astimezone()
    current: list[Mapping[str, Any]] = []
    seen_vehicle_ids: set[str] = set()
    for item in candidates:
        status = str(item.get("status") or "")
        departure = item.get("departure_time")
        try:
            parsed_departure = datetime.fromisoformat(str(departure).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            parsed_departure = None
        if status != "charging" and parsed_departure is not None:
            comparable_now = (
                now.astimezone(parsed_departure.tzinfo) if parsed_departure.tzinfo else now.replace(tzinfo=None)
            )
            if parsed_departure <= comparable_now:
                continue
        vehicle_key = str(item.get("vehicle_id") or item.get("id"))
        if vehicle_key in seen_vehicle_ids:
            continue
        seen_vehicle_ids.add(vehicle_key)
        current.append(item)
    return current


class SupportsLLM(Protocol):
    def with_structured_output(self, schema: type[BaseModel], **kwargs: Any) -> "SupportsLLM": ...

    async def ainvoke(self, input: Any, **kwargs: Any) -> Any: ...


SchemaT = TypeVar("SchemaT", bound=BaseModel)


def _configurable(config: Optional[RunnableConfig]) -> Mapping[str, Any]:
    if not config:
        return {}
    value = config.get("configurable", {})
    return value if isinstance(value, Mapping) else {}


def _llm(config: Optional[RunnableConfig]) -> SupportsLLM:
    llm = _configurable(config).get("llm")
    if llm is None:
        raise RuntimeError("Agent LLM is not configured")
    return cast(SupportsLLM, llm)


def _runtime(state: AgentState, config: Optional[RunnableConfig]) -> tuple[uuid.UUID, AsyncSession]:
    configurable = _configurable(config)
    user_id = state.get("user_id") or configurable.get("user_id")
    db = configurable.get("db")
    if user_id is None:
        raise RuntimeError("Authenticated user is not available in AgentState")
    if db is None:
        raise RuntimeError("Database session is not configured")
    return uuid.UUID(str(user_id)), cast(AsyncSession, db)


def _messages(state: AgentState, system_prompt: str) -> list[BaseMessage]:
    messages: list[BaseMessage] = [SystemMessage(content=system_prompt)]
    for message in state.get("messages", []):
        if isinstance(message, BaseMessage):
            messages.append(message)
        elif isinstance(message, Mapping):
            role = message.get("role", "user")
            content = str(message.get("content", ""))
            messages.append(AIMessage(content=content) if role == "assistant" else HumanMessage(content=content))
        else:
            messages.append(HumanMessage(content=str(message)))
    return messages


async def _structured(
    state: AgentState,
    config: Optional[RunnableConfig],
    prompt: str,
    schema: type[SchemaT],
) -> SchemaT:
    result = (
        await _llm(config)
        .with_structured_output(
            schema,
            method="function_calling",
        )
        .ainvoke(_messages(state, prompt))
    )
    return result if isinstance(result, schema) else schema.model_validate(result)


def _content(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        try:
            decoded = json.loads(content)
            if isinstance(decoded, str):
                return decoded
        except json.JSONDecodeError:
            pass
        return content
    return json.dumps(content, ensure_ascii=False, default=str)


def _latest_user_content(state: AgentState) -> str:
    for message in reversed(state.get("messages", [])):
        if isinstance(message, HumanMessage):
            return _content(message)
        if isinstance(message, Mapping) and message.get("role", "user") == "user":
            return str(message.get("content", ""))
    return ""


def extractor_context(
    state: AgentState,
    *,
    allowed_fields: set[str],
) -> dict[str, Any]:
    """Project only active-workflow context for a capability extractor."""

    messages = state.get("messages", [])
    latest_user_message = ""
    prior_question = ""
    latest_human_index = -1
    for index in range(len(messages) - 1, -1, -1):
        if isinstance(messages[index], HumanMessage):
            latest_user_message = str(messages[index].content)
            latest_human_index = index
            break
    if latest_human_index >= 0:
        for message in reversed(messages[:latest_human_index]):
            if isinstance(message, AIMessage):
                prior_question = str(message.content)
                break
    frame = dict(state.get("dialogue_frame") or {})
    expected = [
        str(field)
        for field in frame.get("expected_fields", [])
        if str(field) in allowed_fields or str(field) == "charging_preference"
    ]
    confirmed = {key: value for key, value in dict(state.get("extracted_data") or {}).items() if key in allowed_fields}
    return {
        "latest_user_message": latest_user_message,
        "active_workflow": frame.get("active_workflow") or state.get("active_capability"),
        "awaiting": frame.get("awaiting"),
        "expected_fields": expected,
        "prior_question": prior_question,
        "confirmed_fields_read_only": confirmed,
        "instruction": (
            "Chỉ trích xuất giá trị mới từ latest_user_message. Các trường đã "
            "xác nhận và câu hỏi trước chỉ dùng để hiểu ngữ cảnh, không chép lại."
        ),
    }


async def _manual_location_update(
    state: AgentState,
    *,
    apply_clarification: bool = True,
) -> dict[str, Any] | None:
    """Geocode a typed place and require one explicit confirmation."""

    missing = set(state.get("missing_fields", []))
    latest = _latest_user_content(state).casefold().strip()
    pending = state.get("pending_location_confirmation")
    if "location_confirmation" in missing and pending:
        if latest in LOCATION_CONFIRM_YES:
            return {
                "current_location": {
                    "latitude": float(pending["latitude"]),
                    "longitude": float(pending["longitude"]),
                    "accuracy_m": None,
                    "observed_at": local_now().isoformat(),
                    "source": pending.get("source", "mapbox_geocoding"),
                    "display_name": pending.get("display_name"),
                },
                "pending_location_confirmation": None,
                "missing_fields": [],
                "validation_message": None,
            }
        if latest in LOCATION_CONFIRM_NO:
            update = {
                "pending_location_confirmation": None,
                "location_search_hint": {
                    "latitude": pending["latitude"],
                    "longitude": pending["longitude"],
                },
                "missing_fields": ["current_location_text"],
                "validation_message": (
                    "Bạn hãy cho mình biết địa chỉ, khu đô thị hoặc địa điểm " "gần vị trí hiện tại."
                ),
            }
            return _bounded_location_clarification(state, update) if apply_clarification else update
        # A place name while a confirmation is pending is a correction, not an
        # invalid yes/no answer. Resolve it immediately instead of repeating the
        # stale candidate forever.
        if len(latest) >= 3:
            hint = (Decimal(str(pending["latitude"])), Decimal(str(pending["longitude"])))
            location = await GeocodingService().forward(_latest_user_content(state), proximity=hint)
            if location is not None:
                corrected = {
                    "latitude": str(location.latitude),
                    "longitude": str(location.longitude),
                    "display_name": location.display_name,
                    "source": location.source,
                }
                update = {
                    "pending_location_confirmation": corrected,
                    "location_search_hint": {
                        "latitude": pending["latitude"],
                        "longitude": pending["longitude"],
                    },
                    "missing_fields": ["location_confirmation"],
                    "validation_message": f"Mình hiểu vị trí của bạn là {location.display_name}. Đúng không?",
                }
                return _bounded_location_clarification(state, update) if apply_clarification else update
        update = {
            "missing_fields": ["location_confirmation"],
            "validation_message": f"Mình hiểu vị trí của bạn là {pending.get('display_name')}. Đúng không?",
        }
        return _bounded_location_clarification(state, update) if apply_clarification else update
    if "current_location_text" not in missing:
        return None
    hint_data = state.get("location_search_hint") or {}
    proximity = None
    if hint_data.get("latitude") is not None and hint_data.get("longitude") is not None:
        proximity = (Decimal(str(hint_data["latitude"])), Decimal(str(hint_data["longitude"])))
    geocoder = GeocodingService()
    location = (
        await geocoder.forward(_latest_user_content(state), proximity=proximity)
        if proximity is not None
        else await geocoder.forward(_latest_user_content(state))
    )
    if location is None:
        update = {
            "missing_fields": ["current_location_text"],
            "validation_message": (
                "Mình chưa xác định được địa điểm đó. Bạn hãy nhập địa chỉ " "hoặc một địa danh cụ thể hơn."
            ),
        }
        return _bounded_location_clarification(state, update) if apply_clarification else update
    pending = {
        "latitude": str(location.latitude),
        "longitude": str(location.longitude),
        "display_name": location.display_name,
        "source": location.source,
    }
    update = {
        "pending_location_confirmation": pending,
        "missing_fields": ["location_confirmation"],
        "validation_message": (f"Mình hiểu vị trí của bạn là {location.display_name}. Đúng không?"),
    }
    return _bounded_location_clarification(state, update) if apply_clarification else update


def _bounded_location_clarification(
    state: AgentState,
    update: dict[str, Any],
) -> dict[str, Any]:
    """Apply the shared per-field clarification budget to location prompts."""

    fields = update.get("missing_fields", [])
    bounded = clarification_update(state, fields, str(update.get("validation_message") or ""))
    message = str(bounded.pop("message"))
    return {
        **update,
        **bounded,
        "validation_message": message,
    }


def _localize_schedule_timestamps(value: Any, key: str = "") -> Any:
    """Convert trusted backend timestamps before they reach the explanation LLM."""

    if isinstance(value, Mapping):
        return {
            item_key: _localize_schedule_timestamps(item_value, str(item_key)) for item_key, item_value in value.items()
        }
    if isinstance(value, list):
        return [_localize_schedule_timestamps(item, key) for item in value]
    if isinstance(value, datetime):
        return ensure_app_timezone(value).isoformat()
    if isinstance(value, str) and any(marker in key.lower() for marker in ("time", "_at", "start", "end")):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
        if parsed.tzinfo is not None:
            return ensure_app_timezone(parsed).isoformat()
    return value


def _tool_error(result: Any, fallback: str) -> Optional[dict[str, Any]]:
    """Normalize a failed backend result into the agent error contract."""

    if not isinstance(result, Mapping):
        return {
            "error_code": "invalid_tool_result",
            "error_message": fallback,
            "retryable": False,
            "next_action": "handle_error",
            "tool_result": {"ok": False, "error": {"code": "invalid_tool_result"}},
        }
    if result.get("ok") is True:
        return None

    raw_error = result.get("error")
    error = raw_error if isinstance(raw_error, Mapping) else {}
    code = str(error.get("code") or "tool_error")
    return {
        "error_code": code,
        "error_message": str(error.get("message") or fallback),
        "retryable": bool(error.get("retryable", code == "internal_error")),
        "next_action": "handle_error",
        "tool_result": dict(result),
    }


def _unexpected_error(exc: Exception) -> dict[str, Any]:
    logger.exception("Agent node failed: %s", exc)
    return {
        "error_code": "node_error",
        "error_message": str(exc),
        "retryable": True,
        "next_action": "handle_error",
    }


__all__ = [
    "SupportsLLM",
    "_canonical_requests_by_vehicle",
    "_configurable",
    "_content",
    "_latest_user_content",
    "_llm",
    "_localize_schedule_timestamps",
    "_manual_location_update",
    "_messages",
    "_runtime",
    "_structured",
    "_tool_error",
    "_unexpected_error",
    "extractor_context",
]

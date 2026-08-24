import json
import logging
import re
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Optional, Protocol, TypeVar, cast

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.prompts import (
    CANCEL_CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT,
    CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT,
    CHARGING_REQUEST_UPDATE_EXTRACTION_SYSTEM_PROMPT,
    INTENT_CLASSIFICATION_SYSTEM_PROMPT,
    MISSING_INFORMATION_SYSTEM_PROMPT,
    NEARBY_STATION_QUERY_EXTRACTION_SYSTEM_PROMPT,
    SCHEDULE_EXPLANATION_SYSTEM_PROMPT,
    SCHEDULE_QUERY_EXTRACTION_SYSTEM_PROMPT,
    STATION_INFORMATION_EXTRACTION_SYSTEM_PROMPT,
)
from src.agents.schemas import (
    ApprovalResume,
    CancelChargingRequestExtraction,
    ChargingRequestExtraction,
    ChargingRequestUpdateExtraction,
    IntentClassification,
    NearbyStationQueryExtraction,
    ScheduleQueryExtraction,
    SensitiveActionExtraction,
    StationInformationExtraction,
)
from src.agents.state import AgentState
from src.agents.tools import (
    approve_action,
    cancel_charging_request,
    create_charging_request,
    find_nearby_charging_stations,
    get_active_charging_session,
    get_charging_schedule,
    get_realtime_station_information,
    list_updatable_charging_requests,
    list_user_vehicles,
    recommend_verified_charging_request,
    reject_action,
    update_charging_request,
)
from src.agents.tools import (
    create_approval_request as create_approval_request_tool,
)
from src.core.timezone import APP_TIMEZONE_NAME, ensure_app_timezone, local_now
from src.services.geocoding import GeocodingService
from src.services.routing import RoutingService

REQUIRED_CHARGING_FIELDS = (
    "vehicle_id",
    "current_soc",
    "target_soc",
)

logger = logging.getLogger(__name__)
SOC_ANSWER_PATTERN = re.compile(r"^\s*\d{1,3}(?:[.,]\d+)?\s*%?\s*$")
SOC_CHARGING_RANGE_PATTERN = re.compile(
    r"\b(?:sạc|sac)\s+từ\s*(\d{1,3})\s*%?\s*"
    r"(?:-|–|—|đến|den|tới|toi|lên|len)\s*(\d{1,3})\s*%?\b",
    re.IGNORECASE,
)
SOC_BARE_RANGE_PATTERN = re.compile(
    r"^\s*(\d{1,3})\s*%?\s*(?:-|–|—|đến|den|tới|toi|lên|len)\s*"
    r"(\d{1,3})\s*%?(?:\s*[,;].*)?$",
    re.IGNORECASE,
)
CURRENT_SOC_STATEMENT_PATTERN = re.compile(
    r"\b(?:pin\s+(?:hiện\s+tại\s+)?(?:còn\s+)?|còn\s+|con\s+)(\d{1,3})\s*%?\b",
    re.IGNORECASE,
)
TARGET_SOC_STATEMENT_PATTERN = re.compile(
    r"\b(?:(?:sạc|sac)\s+(?:lên|len|đến|den|tới|toi)|mục\s*tiêu|muc\s*tieu)\s*(?:là|la)?\s*(\d{1,3})\s*%?\b",
    re.IGNORECASE,
)

LOCATION_CONFIRM_YES = {
    "đúng", "dung", "đúng rồi", "dung roi", "vâng", "vang", "có", "co",
    "chính xác", "chinh xac", "ok", "okay",
}
LOCATION_CONFIRM_NO = {
    "không", "khong", "không đúng", "khong dung", "sai", "chưa đúng", "chua dung",
}

SENSITIVE_ACTION_EXTRACTION_PROMPT = """Trích xuất action nhạy cảm mà người dùng
muốn áp dụng cho phiên sạc đang chạy. Chỉ hỗ trợ reduce_power, pause_charging,
stop_charging và reschedule. Không tự tạo session ID hay giá trị đề xuất. Với
reduce_power phải trích xuất proposed_power_kw. Dữ liệu reschedule đặt trong
proposed_value. Yêu cầu rút đầu sạc dùng stop_charging; hệ thống sẽ bổ sung cờ
unplug_after_stop một cách xác định. Chỉ trả structured output theo schema."""


def _vehicle_label(item: Mapping[str, Any]) -> str:
    model = item.get("vehicle_model")
    if isinstance(model, Mapping) and model.get("display_name"):
        return str(model["display_name"])
    return str(
        item.get("vehicle_model_name")
        or item.get("vehicle_name")  # compatibility with old graph checkpoints
        or item.get("name")  # compatibility with pre-catalog test/checkpoint payloads
        or "Xe điện"
    )


def _public_equipment_label(value: Any, fallback: str = "trụ sạc") -> str:
    """Strip internal ordinal suffixes from names shown to residents."""

    label = re.sub(r"\s*#\s*\d+\b", "", str(value or fallback)).strip()
    return label or fallback


def _compact_vehicle_text(value: Any) -> str:
    return "".join(character for character in str(value).casefold() if character.isalnum())


def _vehicle_model_aliases(item: Mapping[str, Any]) -> set[str]:
    """Build trusted compact aliases such as ``vf6`` from catalog labels."""

    label = _vehicle_label(item)
    compact = _compact_vehicle_text(label)
    aliases = {compact} if compact else set()
    if compact.startswith("vinfast") and len(compact) > len("vinfast"):
        aliases.add(compact[len("vinfast") :])
    model_match = re.search(r"vf\s*\d+[a-z0-9]*", label, re.IGNORECASE)
    if model_match:
        aliases.add(_compact_vehicle_text(model_match.group(0)))
    return aliases


def _looks_like_new_charging_request(content: str) -> bool:
    """Correct the common LLM ambiguity between creating and re-optimizing."""

    normalized = content.casefold()
    starts_new_request = any(
        phrase in normalized
        for phrase in (
            "sạc xe",
            "sac xe",
            "tôi cần sạc",
            "toi can sac",
            "muốn sạc xe",
            "muon sac xe",
            "đặt sạc",
            "dat sac",
            "tìm trụ sạc",
            "tim tru sac",
            "tìm trạm sạc",
            "tim tram sac",
            "sạc tại trạm này",
            "sac tai tram nay",
            "sạc ở trạm này",
            "sac o tram nay",
            "sạc tại trạm đó",
            "sac tai tram do",
            "sạc ở trạm đó",
            "sac o tram do",
        )
    )
    references_existing = any(
        phrase in normalized
        for phrase in (
            "tối ưu lại",
            "toi uu lai",
            "lịch hiện",
            "lich hien",
            "yêu cầu hiện",
            "yeu cau hien",
            "yêu cầu đã",
            "yeu cau da",
        )
    )
    return starts_new_request and not references_existing


def _references_context_station_for_charging(content: str) -> bool:
    """Recognize a charging command that points at the station in chat state."""

    normalized = " ".join(content.casefold().split())
    charging_action = "sạc" in normalized or "sac" in normalized
    station_reference = any(
        phrase in normalized
        for phrase in (
            "trạm này",
            "tram nay",
            "trạm đó",
            "tram do",
            "tại đây",
            "tai day",
            "ở đây",
            "o day",
        )
    )
    return charging_action and station_reference


def _explicit_soc_pair(content: str) -> tuple[int, int] | None:
    """Parse an explicit phrase such as ``sạc từ 50-70`` deterministically."""

    normalized = content.casefold()
    match = SOC_CHARGING_RANGE_PATTERN.search(normalized)
    if match is None:
        match = SOC_BARE_RANGE_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    current_soc, target_soc = (int(value) for value in match.groups())
    if current_soc > 100 or target_soc > 100:
        return None
    return current_soc, target_soc


def _explicit_soc_values(
    content: str,
    missing_fields: Sequence[str],
) -> dict[str, int]:
    """Map explicit SoC values using wording and the field currently missing."""

    pair = _explicit_soc_pair(content)
    if pair is not None:
        return {"current_soc": pair[0], "target_soc": pair[1]}

    normalized = content.casefold().strip()
    values: dict[str, int] = {}
    current_match = CURRENT_SOC_STATEMENT_PATTERN.search(normalized)
    target_match = TARGET_SOC_STATEMENT_PATTERN.search(normalized)
    if current_match is not None and int(current_match.group(1)) <= 100:
        values["current_soc"] = int(current_match.group(1))
    if target_match is not None and int(target_match.group(1)) <= 100:
        values["target_soc"] = int(target_match.group(1))
    if values:
        return values

    if SOC_ANSWER_PATTERN.fullmatch(normalized) is None:
        return {}
    numeric_value = int(normalized.rstrip("%").strip().replace(",", ".").split(".")[0])
    if numeric_value > 100:
        return {}
    missing = set(missing_fields)
    if "current_soc" in missing:
        return {"current_soc": numeric_value}
    if "target_soc" in missing:
        return {"target_soc": numeric_value}
    return {}


def _explicit_charging_preference(
    content: str,
    missing_fields: Sequence[str],
) -> bool | None:
    """Return a preference only when the user stated it unambiguously."""

    normalized = " ".join(content.casefold().strip().split())
    if any(
        phrase in normalized
        for phrase in (
            "không sạc ngay",
            "không cần sạc ngay",
            "chọn giờ tối ưu",
            "chọn khung giờ",
        )
    ):
        return False
    if any(
        phrase in normalized
        for phrase in ("sạc ngay", "sac ngay", "ngay bây giờ", "ngay bay gio")
    ) or normalized == "ngay":
        return True
    if "charging_preference" in missing_fields:
        if normalized in {"có", "co", "đồng ý", "dong y"}:
            return True
        if normalized in {"không", "khong", "chưa", "chua"}:
            return False
    return None


def _looks_like_nearby_station_search(content: str) -> bool:
    normalized = content.casefold()
    discovery = any(
        phrase in normalized
        for phrase in (
            "trạm quanh đây",
            "trạm sạc quanh đây",
            "trạm gần đây",
            "trạm gần tôi",
            "trạm gần nhất",
            "trong bán kính",
        )
    )
    charging_action = any(
        phrase in normalized
        for phrase in ("để sạc xe", "tôi cần sạc", "muốn sạc xe", "sạc lên", "đặt sạc")
    )
    return discovery and not charging_action


def _looks_like_station_status_question(content: str) -> bool:
    normalized = content.casefold()
    return "trạm" in normalized and any(
        phrase in normalized
        for phrase in (
            "thông tin",
            "tình trạng",
            "trạng thái",
            "còn trống",
            "bao nhiêu cổng",
            "công suất",
            "đang hoạt động",
        )
    )


def _looks_like_directions_request(content: str) -> bool:
    normalized = " ".join(content.casefold().split())
    return any(
        phrase in normalized
        for phrase in (
            "chỉ đường", "chi duong", "đường đến", "duong den",
            "đi tới trạm", "di toi tram", "đi đến trạm", "di den tram",
        )
    )


def _continues_legacy_optimize_selection(state: AgentState, content: str) -> bool:
    """Recover checkpoints created before optimize selection became pending."""

    normalized = content.casefold().strip()
    if not normalized or len(normalized) > 60:
        return False
    if any(
        action in normalized
        for action in (
            "hủy",
            "huy",
            "xem lịch",
            "xem lich",
            "cập nhật",
            "cap nhat",
            "dừng sạc",
            "dung sac",
        )
    ):
        return False
    for message in reversed(state.get("messages", [])[:-1]):
        if isinstance(message, AIMessage) and (
            "cho biết biển số hoặc mẫu xe cần tối ưu"
            in str(message.content).casefold()
        ):
            return True
    return False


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
            parsed_departure = datetime.fromisoformat(
                str(departure).replace("Z", "+00:00")
            )
        except (TypeError, ValueError):
            parsed_departure = None
        if status != "charging" and parsed_departure is not None:
            comparable_now = now.astimezone(parsed_departure.tzinfo) if parsed_departure.tzinfo else now.replace(tzinfo=None)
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


async def _manual_location_update(state: AgentState) -> dict[str, Any] | None:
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
            return {
                "pending_location_confirmation": None,
                "location_search_hint": {
                    "latitude": pending["latitude"],
                    "longitude": pending["longitude"],
                },
                "missing_fields": ["current_location_text"],
                "validation_message": (
                    "Bạn hãy cho mình biết địa chỉ, khu đô thị hoặc địa điểm "
                    "gần vị trí hiện tại."
                ),
            }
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
                return {
                    "pending_location_confirmation": corrected,
                    "location_search_hint": {
                        "latitude": pending["latitude"],
                        "longitude": pending["longitude"],
                    },
                    "missing_fields": ["location_confirmation"],
                    "validation_message": f"Mình hiểu vị trí của bạn là {location.display_name}. Đúng không?",
                }
        return {"missing_fields": ["location_confirmation"], "validation_message": f"Mình hiểu vị trí của bạn là {pending.get('display_name')}. Đúng không?"}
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
        return {
            "missing_fields": ["current_location_text"],
            "validation_message": (
                "Mình chưa xác định được địa điểm đó. Bạn hãy nhập địa chỉ "
                "hoặc một địa danh cụ thể hơn."
            ),
        }
    pending = {
        "latitude": str(location.latitude),
        "longitude": str(location.longitude),
        "display_name": location.display_name,
        "source": location.source,
    }
    return {
        "pending_location_confirmation": pending,
        "missing_fields": ["location_confirmation"],
        "validation_message": (
            f"Mình hiểu vị trí của bạn là {location.display_name}. Đúng không?"
        ),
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
    if isinstance(result, Mapping) and result.get("ok") is False:
        error = result.get("error")
        if isinstance(error, Mapping):
            return {
                "error_code": str(error.get("code", "tool_error")),
                "error_message": str(error.get("message", fallback)),
                "retryable": error.get("code") == "internal_error",
                "next_action": "handle_error",
                "tool_result": dict(result),
            }
    return None


def _unexpected_error(exc: Exception) -> dict[str, Any]:
    logger.exception("Agent node failed: %s", exc)
    return {
        "error_code": "node_error",
        "error_message": str(exc),
        "retryable": True,
        "next_action": "handle_error",
    }


async def classify_intent_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Classify the latest user request and store its supported intent."""

    try:
        pending_request = bool(state.get("missing_fields") and state.get("next_action") == "wait_for_user")
        pending_intent = state.get("intent")
        classification = await _structured(
            state,
            config,
            INTENT_CLASSIFICATION_SYSTEM_PROMPT,
            IntentClassification,
        )
        intent = classification.intent
        # Short answers such as "1", "36%" or "sạc ngay" are often
        # classified as unknown/general in isolation. Preserve the pending
        # request only for those ambiguous answers; an explicit new intent
        # (for example viewing schedules) must take precedence.
        latest_answer = _latest_user_content(state)
        contextual_station_id = state.get("selected_station_id") or state.get(
            "preferred_station_id"
        )
        references_context_station = (
            contextual_station_id is not None
            and _references_context_station_for_charging(latest_answer)
        )
        if _looks_like_directions_request(latest_answer):
            intent = "get_directions"
        elif _looks_like_nearby_station_search(latest_answer):
            intent = "find_nearby_stations"
        elif references_context_station:
            # "Sạc tại trạm này" is a create command, not another station
            # lookup. Resolve "this station" from trusted graph state.
            intent = "create_charging_request"
        elif _looks_like_station_status_question(latest_answer):
            intent = "get_station_realtime"
        elif intent in {
            "optimize_charging_request",
            "update_charging_request",
        } and _looks_like_new_charging_request(latest_answer):
            intent = "create_charging_request"
        elif _continues_legacy_optimize_selection(state, latest_answer) and intent in {
            "unknown",
            "general_question",
            "list_user_vehicles",
        }:
            intent = "optimize_charging_request"
        if pending_request and (
            intent in {"unknown", "general_question"}
            or _looks_like_pending_answer(latest_answer, state.get("missing_fields", []))
        ):
            intent = (
                pending_intent
                if pending_intent
                in {
                    "create_charging_request",
                    "update_charging_request",
                    "cancel_charging_request",
                    "optimize_charging_request",
                    "find_nearby_stations",
                    "get_station_realtime",
                    "get_directions",
                }
                else "create_charging_request"
            )
        update: dict[str, Any] = {
            "intent": intent,
            "error_code": None,
            "error_message": None,
            "retryable": False,
            "next_action": intent,
        }
        explicit_new_charging_request = (
            intent == "create_charging_request"
            and _looks_like_new_charging_request(latest_answer)
        )
        continuing = (
            pending_request
            and intent == pending_intent
            and not explicit_new_charging_request
        )
        if not continuing:
            update.update(
                extracted_data={},
                missing_fields=[],
                vehicle_options=[],
                validation_message=None,
                tool_result=None,
                optimization_result=None,
                vehicle_id=None,
                charging_request_id=None,
                charging_schedule_id=None,
                charging_session_id=None,
                approval_request_id=None,
                pending_action=None,
                approval_decision=None,
                approval_response_note=None,
                awaiting_approval=False,
                map_station_ids=[],
                map_station_focus_id=None,
                verified_offers=[],
                selected_station_id=(
                    contextual_station_id if references_context_station else None
                ),
            )
            if references_context_station:
                update["preferred_station_id"] = contextual_station_id
            if intent == "update_charging_request" and state.get("charging_request_id") is not None:
                update["charging_request_id"] = state["charging_request_id"]
            if intent == "cancel_charging_request" and state.get("charging_request_id") is not None:
                update["charging_request_id"] = state["charging_request_id"]
        return update
    except Exception as exc:
        return _unexpected_error(exc)


def _looks_like_pending_answer(content: str, missing_fields: list[str]) -> bool:
    normalized = content.casefold().strip()
    if not normalized:
        return False
    if {"current_soc", "target_soc"}.intersection(missing_fields):
        return bool(_explicit_soc_values(normalized, missing_fields))
    if "vehicle_id" in missing_fields and normalized.isdigit():
        return True
    if "charging_preference" in missing_fields:
        return any(
            phrase in normalized
            for phrase in (
                "sạc ngay",
                "ngay bây giờ",
                "giờ lấy xe",
                "trước ",
                "tối lấy",
                "tối nay",
                "sáng lấy",
                "sáng mai",
                "chiều lấy",
                "chiều nay",
                "mai lấy",
                "tiếng nữa",
                "tiếng sau",
                "phút nữa",
                "nữa lấy",
            )
        )
    if "departure_time" in missing_fields:
        return any(
            marker in normalized
            for marker in (
                "giờ",
                "ngày",
                "mai",
                "hôm nay",
                "tối",
                "sáng",
                "chiều",
                "đêm",
                ":",
            )
        )
    if "charging_request_id" in missing_fields:
        return normalized.isdigit()
    if "update_fields" in missing_fields:
        return bool(SOC_ANSWER_PATTERN.fullmatch(normalized)) or any(
            marker in normalized for marker in ("giờ", "ngày", "mai", "hôm nay", ":", "soc", "%")
        )
    if "current_location_text" in missing_fields:
        return len(normalized) >= 3
    if "location_confirmation" in missing_fields:
        return normalized in {
            "đúng", "dung", "đúng rồi", "dung roi", "vâng", "vang", "có", "co",
            "không", "khong", "không đúng", "khong dung",
        }
    if "station_query" in missing_fields:
        return len(normalized) >= 2
    return False


async def extract_charging_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Extract only explicitly supplied charging-request fields from conversation."""

    try:
        location_update = await _manual_location_update(state)
        if (
            location_update is not None
            and location_update.get("current_location") is None
        ):
            return {
                **location_update,
                "next_action": "ask_missing_information",
            }
        current_time = local_now()
        extraction_prompt = (
            f"{CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT}\n\n"
            f"Thời điểm hiện tại của hệ thống là {current_time.isoformat()} "
            f"({APP_TIMEZONE_NAME}). "
            "Hãy dùng chính mốc này để diễn giải hôm nay, tối nay, ngày mai và "
            "mọi thời gian tương đối. departure_time phải kèm offset +07:00."
        )
        # Only the newest user message may contribute raw values. Structured
        # fields collected during this charging workflow are merged below;
        # older conversation messages must never leak a vehicle or SoC into a
        # new request.
        extraction_state: AgentState = {
            "messages": [HumanMessage(content=_latest_user_content(state))]
        }
        extraction = await _structured(
            extraction_state,
            config,
            extraction_prompt,
            ChargingRequestExtraction,
        )
        extracted = dict(state.get("extracted_data", {}))
        newest_values = extraction.model_dump(exclude_none=True)
        latest_answer = _latest_user_content(state)
        explicit_soc_values = _explicit_soc_values(
            latest_answer,
            state.get("missing_fields", []),
        )
        if explicit_soc_values:
            newest_values.pop("current_soc", None)
            newest_values.pop("target_soc", None)
            newest_values.update(explicit_soc_values)
        explicit_preference = _explicit_charging_preference(
            latest_answer,
            state.get("missing_fields", []),
        )
        if newest_values.get("departure_time") is not None:
            newest_values["charge_immediately"] = False
        elif explicit_preference is not None:
            newest_values["charge_immediately"] = explicit_preference
        else:
            newest_values.pop("charge_immediately", None)
        extracted.update(newest_values)
        selected_station_id = state.get("selected_station_id") or state.get(
            "preferred_station_id"
        )
        if extraction.station_id is not None:
            selected_station_id = extraction.station_id
        elif extraction.station_query and not (
            selected_station_id is not None
            and _references_context_station_for_charging(latest_answer)
        ):
            user_id, db = _runtime(state, config)
            station_result = await get_realtime_station_information.ainvoke(
                {
                    "station_id": None,
                    "station_query": extraction.station_query,
                    "user_id": user_id,
                    "db": db,
                }
            )
            error = _tool_error(station_result, "Không thể xác định trạm sạc")
            if error:
                return error
            station = station_result.get("data", {}).get("station")
            candidates = station_result.get("data", {}).get("candidates") or []
            if station is None:
                options = "\n".join(
                    f"{index}. {item['name']} ({item['code']})"
                    for index, item in enumerate(candidates, start=1)
                )
                return {
                    "error_code": "selection_required",
                    "error_message": "Hãy chỉ định chính xác trạm muốn sạc:\n" + options,
                    "retryable": False,
                    "next_action": "handle_error",
                }
            selected_station_id = uuid.UUID(str(station["id"]))
        if selected_station_id is not None:
            extracted["preferred_station_id"] = selected_station_id
        update: dict[str, Any] = {
            "extracted_data": extracted,
            "validation_message": None,
            "next_action": "resolve_vehicle",
        }
        if location_update is not None:
            update.update(location_update)
            update["next_action"] = "resolve_vehicle"
        if selected_station_id is not None:
            update["selected_station_id"] = selected_station_id
            update["preferred_station_id"] = selected_station_id
        if extraction.vehicle_id is not None:
            update["vehicle_id"] = extraction.vehicle_id
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def extract_charging_request_update_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Extract only target/deadline changes for an existing request."""

    try:
        current_time = local_now()
        prompt = (
            f"{CHARGING_REQUEST_UPDATE_EXTRACTION_SYSTEM_PROMPT}\n\n"
            f"Thời điểm hiện tại là {current_time.isoformat()} "
            f"({APP_TIMEZONE_NAME}). departure_time phải kèm offset +07:00."
        )
        extraction = await _structured(
            state, config, prompt, ChargingRequestUpdateExtraction
        )
        extracted = dict(state.get("extracted_data", {}))
        extracted.update(extraction.model_dump(exclude_none=True))
        update: dict[str, Any] = {
            "extracted_data": extracted,
            "validation_message": None,
            "next_action": "resolve_charging_request_update",
        }
        if extraction.charging_request_id is not None:
            update["charging_request_id"] = extraction.charging_request_id
        if extraction.vehicle_id is not None:
            update["vehicle_id"] = extraction.vehicle_id
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def resolve_charging_request_update_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Resolve exactly one owned non-terminal request without guessing."""

    try:
        user_id, db = _runtime(state, config)
        result = await list_updatable_charging_requests.ainvoke(
            {"user_id": user_id, "db": db}
        )
        error = _tool_error(result, "Không thể lấy các yêu cầu sạc có thể sửa")
        if error:
            return error
        requests = list(result.get("data", []))
        if not requests:
            return {
                "error_code": "resource_not_found",
                "error_message": "Bạn không có yêu cầu sạc nào đang hoạt động để cập nhật.",
                "retryable": False,
                "next_action": "handle_error",
            }

        extracted = dict(state.get("extracted_data", {}))
        explicit_id = extracted.get("charging_request_id")
        contextual_id = state.get("charging_request_id")
        vehicle_id = extracted.get("vehicle_id") or state.get("vehicle_id")
        latest = _latest_user_content(state).casefold().strip()
        compact = "".join(character for character in latest if character.isalnum())

        matches: list[dict[str, Any]] = []
        if explicit_id is not None:
            matches = [item for item in requests if str(item.get("id")) == str(explicit_id)]
        elif vehicle_id is not None:
            matches = [item for item in requests if str(item.get("vehicle_id")) == str(vehicle_id)]
        elif latest.isdigit() and 1 <= int(latest) <= len(requests):
            matches = [requests[int(latest) - 1]]
        else:
            for item in requests:
                name = _vehicle_label(item).casefold()
                plate = str(item.get("license_plate") or "").casefold()
                compact_name = "".join(
                    character for character in name if character.isalnum()
                )
                name_parts = re.findall(r"[a-z0-9]+", name)
                compact_aliases = {
                    "".join(name_parts[index:])
                    for index in range(len(name_parts))
                }
                compact_plate = "".join(character for character in plate if character.isalnum())
                tokens = [
                    token
                    for token in name.replace("-", " ").split()
                    if len(token) >= 3 and token not in {"xe", "car"}
                ]
                if (
                    (name and name in latest)
                    or any(token in latest for token in tokens)
                    or (compact_name and compact_name in compact)
                    or any(
                        len(alias) >= 3 and alias in compact
                        for alias in compact_aliases
                    )
                    or (compact_plate and compact_plate in compact)
                ):
                    matches.append(item)
            if not matches and contextual_id is not None:
                matches = [
                    item for item in requests if str(item.get("id")) == str(contextual_id)
                ]
            if not matches and len(requests) == 1:
                matches = requests

        if len(matches) == 1:
            request_id = uuid.UUID(str(matches[0]["id"]))
            extracted["charging_request_id"] = request_id
            return {
                "charging_request_id": request_id,
                "vehicle_id": uuid.UUID(str(matches[0]["vehicle_id"])),
                "extracted_data": extracted,
                "missing_fields": [],
                "tool_result": {"ok": True, "data": matches[0]},
                "next_action": "validate_charging_request_update",
            }
        if explicit_id is not None and not matches:
            return {
                "error_code": "resource_not_found",
                "error_message": "Không tìm thấy yêu cầu sạc đang hoạt động phù hợp.",
                "retryable": False,
                "next_action": "handle_error",
            }
        return {
            "extracted_data": extracted,
            "missing_fields": ["charging_request_id"],
            "tool_result": {"ok": True, "data": requests},
            "next_action": "ask_charging_request_update_information",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def validate_charging_request_update_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Validate mutable fields against the user-provided request SoC."""

    try:
        del config
        extracted = dict(state.get("extracted_data", {}))
        missing = []
        validation_message = None
        target_soc = extracted.get("target_soc")
        request_data = (state.get("tool_result") or {}).get("data", {})
        current_soc = request_data.get("current_soc")

        if (
            target_soc is not None
            and current_soc is not None
            and Decimal(str(target_soc)) <= Decimal(str(current_soc))
        ):
            extracted.pop("target_soc", None)
            missing.append("update_fields")
            validation_message = (
                f"Mức pin mục tiêu phải lớn hơn mức pin hiện tại {current_soc}%. "
                "Bạn muốn đổi mục tiêu thành bao nhiêu phần trăm?"
            )
        elif target_soc is None and extracted.get("departure_time") is None:
            missing.append("update_fields")
        return {
            "extracted_data": extracted,
            "missing_fields": missing,
            "validation_message": validation_message,
            "next_action": (
                "ask_charging_request_update_information"
                if missing
                else "update_charging_request"
            ),
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def ask_charging_request_update_information_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Ask a deterministic follow-up for request choice or changed values."""

    del config
    missing = state.get("missing_fields", [])
    validation_message = state.get("validation_message")
    if validation_message:
        return {
            "messages": [AIMessage(content=validation_message)],
            "validation_message": None,
            "next_action": "wait_for_user",
        }
    if "charging_request_id" in missing:
        options = (state.get("tool_result") or {}).get("data", [])
        lines = []
        for index, item in enumerate(options, start=1):
            name = _vehicle_label(item)
            plate = item.get("license_plate") or "chưa có biển số"
            target = item.get("target_soc")
            deadline = _display_schedule_time(item.get("departure_time"))
            lines.append(
                f"{index}. {name} – {plate}, mục tiêu {target}%, hạn {deadline}"
            )
        message = (
            "Bạn muốn sửa yêu cầu nào?\n"
            + "\n".join(lines)
            + "\nHãy trả lời bằng số thứ tự, tên xe hoặc biển số."
        )
    else:
        message = (
            "Bạn muốn đổi mức pin mục tiêu thành bao nhiêu phần trăm, "
            "deadline thành thời điểm nào, hoặc cả hai?"
        )
    return {
        "messages": [AIMessage(content=message)],
        "next_action": "wait_for_user",
    }


async def resolve_cancel_charging_request_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Resolve one owned non-terminal request before cancellation."""

    try:
        extraction = await _structured(
            state,
            config,
            CANCEL_CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT,
            CancelChargingRequestExtraction,
        )
        user_id, db = _runtime(state, config)
        result = await list_updatable_charging_requests.ainvoke(
            {"user_id": user_id, "db": db}
        )
        error = _tool_error(result, "Không thể lấy các yêu cầu sạc có thể hủy")
        if error:
            return error
        requests = list(result.get("data", []))
        if not requests:
            return {
                "error_code": "resource_not_found",
                "error_message": "Bạn không có yêu cầu sạc nào đang hoạt động để hủy.",
                "retryable": False,
                "next_action": "handle_error",
            }

        explicit_id = extraction.charging_request_id
        contextual_id = state.get("charging_request_id")
        latest = _latest_user_content(state).casefold().strip()
        compact = "".join(character for character in latest if character.isalnum())
        matches: list[dict[str, Any]] = []
        if explicit_id is not None:
            matches = [item for item in requests if str(item.get("id")) == str(explicit_id)]
        elif extraction.vehicle_id is not None:
            matches = [
                item
                for item in requests
                if str(item.get("vehicle_id")) == str(extraction.vehicle_id)
            ]
        elif latest.isdigit() and 1 <= int(latest) <= len(requests):
            matches = [requests[int(latest) - 1]]
        else:
            for item in requests:
                name = _vehicle_label(item).casefold()
                plate = str(item.get("license_plate") or "").casefold()
                compact_plate = "".join(
                    character for character in plate if character.isalnum()
                )
                name_parts = re.findall(r"[a-z0-9]+", name)
                aliases = {
                    "".join(name_parts[index:])
                    for index in range(len(name_parts))
                }
                if (
                    (name and name in latest)
                    or any(len(alias) >= 3 and alias in compact for alias in aliases)
                    or (compact_plate and compact_plate in compact)
                ):
                    matches.append(item)
            if not matches and contextual_id is not None:
                matches = [
                    item for item in requests if str(item.get("id")) == str(contextual_id)
                ]
            if not matches and len(requests) == 1:
                matches = requests

        if len(matches) == 1:
            request_id = uuid.UUID(str(matches[0]["id"]))
            return {
                "charging_request_id": request_id,
                "vehicle_id": uuid.UUID(str(matches[0]["vehicle_id"])),
                "missing_fields": [],
                "tool_result": {"ok": True, "data": matches[0]},
                "next_action": "cancel_charging_request",
            }
        if explicit_id is not None and not matches:
            return {
                "error_code": "resource_not_found",
                "error_message": "Không tìm thấy yêu cầu sạc đang hoạt động phù hợp.",
                "retryable": False,
                "next_action": "handle_error",
            }
        return {
            "missing_fields": ["charging_request_id"],
            "tool_result": {"ok": True, "data": requests},
            "next_action": "ask_cancel_charging_request_information",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def ask_cancel_charging_request_information_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Ask the user to disambiguate multiple cancellable requests."""

    del config
    options = (state.get("tool_result") or {}).get("data", [])
    lines = []
    for index, item in enumerate(options, start=1):
        name = _vehicle_label(item)
        plate = item.get("license_plate") or "chưa có biển số"
        deadline = _display_schedule_time(item.get("departure_time"))
        lines.append(f"{index}. {name} – {plate}, hạn {deadline}")
    return {
        "messages": [
            AIMessage(
                content=(
                    "Bạn muốn hủy lịch nào?\n"
                    + "\n".join(lines)
                    + "\nHãy trả lời bằng số thứ tự, tên xe hoặc biển số."
                )
            )
        ],
        "next_action": "wait_for_user",
    }


async def resolve_vehicle_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Resolve the user's vehicle without guessing when multiple choices exist."""

    try:
        user_id, db = _runtime(state, config)
        extracted = dict(state.get("extracted_data", {}))
        candidate = (
            state.get("vehicle_id")
            or extracted.get("vehicle_id")
            or state.get("selected_vehicle_id")
        )
        vehicles = list(state.get("vehicle_options") or [])
        result: dict[str, Any] | None = None
        if not vehicles:
            result = await list_user_vehicles.ainvoke(
                {
                    "active_only": True,
                    "available_for_new_request": True,
                    "user_id": user_id,
                    "db": db,
                }
            )
            error = _tool_error(result, "Không thể lấy danh sách xe")
            if error:
                return error
            vehicles = list(result.get("data", []))

        if candidate is not None:
            matches = [
                vehicle
                for vehicle in vehicles
                if str(vehicle.get("id")) == str(candidate)
            ]
            if len(matches) == 1:
                vehicle_id = uuid.UUID(str(matches[0]["id"]))
                extracted["vehicle_id"] = vehicle_id
                return {
                    "vehicle_id": vehicle_id,
                    "vehicle_options": vehicles,
                    "extracted_data": extracted,
                    "missing_fields": [],
                    "next_action": "validate_required_data",
                }
            return {
                "error_code": "vehicle_has_active_request",
                "error_message": (
                    "Xe này đã có yêu cầu hoặc lịch sạc đang hoạt động. "
                    "Hãy yêu cầu cập nhật/đổi lịch nếu bạn muốn thay đổi lịch hiện tại."
                ),
                "retryable": False,
                "next_action": "handle_error",
            }

        selection = _latest_user_content(state).casefold().strip()
        compact_selection = "".join(character for character in selection if character.isalnum())
        matches = []
        if selection:
            if selection.isdigit() and 1 <= int(selection) <= len(vehicles):
                matches = [vehicles[int(selection) - 1]]
            for vehicle in vehicles:
                name = _vehicle_label(vehicle).casefold()
                plate = str(vehicle.get("license_plate") or "").casefold()
                name_tokens = [
                    token for token in name.replace("-", " ").split() if len(token) >= 3 and token not in {"xe", "car"}
                ]
                compact_plate = "".join(character for character in plate if character.isalnum())
                model_alias_match = any(
                    len(alias) >= 3 and alias in compact_selection
                    for alias in _vehicle_model_aliases(vehicle)
                )
                if not matches and (
                    selection == name
                    or selection in name
                    or any(token in selection for token in name_tokens)
                    or (compact_plate and compact_plate in compact_selection)
                    or model_alias_match
                ):
                    matches.append(vehicle)
        if len(matches) == 1:
            vehicle_id = uuid.UUID(str(matches[0]["id"]))
            extracted["vehicle_id"] = vehicle_id
            return {
                "vehicle_id": vehicle_id,
                "vehicle_options": vehicles,
                "extracted_data": extracted,
                "missing_fields": [],
                "next_action": "validate_required_data",
            }
        if len(vehicles) == 1:
            vehicle_id = uuid.UUID(str(vehicles[0]["id"]))
            extracted["vehicle_id"] = vehicle_id
            return {
                "vehicle_id": vehicle_id,
                "vehicle_options": vehicles,
                "extracted_data": extracted,
                "missing_fields": [],
                "next_action": "validate_required_data",
            }
        if not vehicles:
            return {
                "error_code": "vehicle_not_found",
                "error_message": (
                    "Bạn không có xe nào có thể tạo yêu cầu sạc mới. "
                    "Các xe đang có yêu cầu/lịch sạc chỉ xuất hiện khi bạn yêu cầu cập nhật hoặc đổi lịch."
                ),
                "retryable": False,
                "next_action": "handle_error",
            }
        return {
            "extracted_data": extracted,
            "missing_fields": ["vehicle_id"],
            "vehicle_options": vehicles,
            "tool_result": result or {"ok": True, "data": vehicles},
            "next_action": "ask_missing_information",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def list_user_vehicles_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Return the authenticated user's active vehicles without LLM inference."""

    try:
        user_id, db = _runtime(state, config)
        result = await list_user_vehicles.ainvoke({"active_only": True, "user_id": user_id, "db": db})
        error = _tool_error(result, "Không thể lấy danh sách xe")
        if error:
            return error
        vehicles = result.get("data", [])
        if not vehicles:
            message = "Bạn chưa có xe đang hoạt động trong tài khoản."
        else:
            lines = []
            for index, vehicle in enumerate(vehicles, start=1):
                name = _vehicle_label(vehicle)
                plate = vehicle.get("license_plate") or "chưa có biển số"
                capacity = vehicle.get("battery_capacity_kwh")
                lines.append(f"{index}. {name} – {plate}, pin {capacity} kWh")
            message = "Các xe đang hoạt động của bạn:\n" + "\n".join(lines)
        return {
            "messages": [AIMessage(content=message)],
            "tool_result": result,
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def validate_required_data_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Validate conversational charging data before creating a domain request."""

    del config
    extracted = dict(state.get("extracted_data", {}))
    if state.get("vehicle_id") is not None:
        extracted["vehicle_id"] = state["vehicle_id"]
    missing = [field for field in REQUIRED_CHARGING_FIELDS if extracted.get(field) is None]
    if extracted.get("charge_immediately") is None:
        if extracted.get("departure_time") is not None:
            extracted["charge_immediately"] = False
        else:
            missing.append("charging_preference")
    if extracted.get("charge_immediately") is False and extracted.get("departure_time") is None:
        missing.append("departure_time")
    location = state.get("current_location") or {}
    if location.get("latitude") is None or location.get("longitude") is None:
        missing.append("current_location_text")
        validation_message = (
            "Bạn chưa cấp quyền vị trí cho trình duyệt. Hãy cấp quyền rồi thử "
            "lại, hoặc nhập địa chỉ/khu vực hiện tại để mình xác nhận."
            if state.get("location_permission_denied")
            else "Mình chưa nhận được vị trí thực từ trình duyệt. Hãy đợi định "
            "vị hoàn tất hoặc nhập địa chỉ/khu vực hiện tại để mình xác nhận."
        )
    else:
        validation_message = None
    current_soc = extracted.get("current_soc")
    target_soc = extracted.get("target_soc")
    if (
        current_soc is not None
        and target_soc is not None
        and Decimal(str(target_soc)) <= Decimal(str(current_soc))
    ):
        extracted.pop("target_soc", None)
        if "target_soc" not in missing:
            missing.append("target_soc")
        validation_message = (
            f"Mức pin mục tiêu phải lớn hơn mức pin hiện tại {current_soc}%. "
            "Bạn muốn sạc lên bao nhiêu phần trăm?"
        )
    return {
        "extracted_data": extracted,
        "missing_fields": missing,
        "validation_message": validation_message,
        "next_action": "ask_missing_information" if missing else "create_charging_request",
    }


async def ask_missing_information_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Ask a concise follow-up containing only fields still required."""

    try:
        missing = state.get("missing_fields", [])
        vehicle_options = state.get("vehicle_options") or (
            state.get("tool_result") or {}
        ).get("data", [])
        validation_message = state.get("validation_message")
        if validation_message:
            return {
                "messages": [AIMessage(content=validation_message)],
                "validation_message": None,
                "next_action": "wait_for_user",
            }
        if "current_location_text" in missing:
            return {
                "messages": [
                    AIMessage(
                        content=(
                            "Mình chưa có vị trí để tìm trạm phù hợp. Bạn hãy "
                            "nhập địa chỉ, khu đô thị hoặc địa điểm gần bạn."
                        )
                    )
                ],
                "next_action": "wait_for_user",
            }
        if "vehicle_id" in missing and vehicle_options:
            choices = []
            for index, vehicle in enumerate(vehicle_options, start=1):
                name = _vehicle_label(vehicle)
                plate = vehicle.get("license_plate") or "chưa có biển số"
                choices.append(f"{index}. {name} – {plate}")
            return {
                "messages": [
                    AIMessage(
                        content=(
                            "Bạn muốn sạc xe nào?\n"
                            + "\n".join(choices)
                            + "\nBạn có thể trả lời bằng tên xe, số thứ tự hoặc biển số."
                        )
                    )
                ],
                "next_action": "wait_for_user",
            }
        context = HumanMessage(
            content=json.dumps(
                {"missing_fields": missing, "vehicle_options": vehicle_options},
                ensure_ascii=False,
                default=str,
            )
        )
        response = await _llm(config).ainvoke([SystemMessage(content=MISSING_INFORMATION_SYSTEM_PROMPT), context])
        return {
            "messages": [AIMessage(content=_content(response))],
            "next_action": "wait_for_user",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def create_charging_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Call the charging-request tool after required data has been collected."""

    try:
        user_id, db = _runtime(state, config)
        data = state.get("extracted_data", {})
        current_location = state.get("current_location") or {}
        result = await create_charging_request.ainvoke(
            {
                "vehicle_id": data["vehicle_id"],
                "current_soc": data["current_soc"],
                "target_soc": data["target_soc"],
                "departure_time": data.get("departure_time"),
                "charge_immediately": bool(data.get("charge_immediately")),
                "origin_latitude": current_location.get("latitude"),
                "origin_longitude": current_location.get("longitude"),
                "location_accuracy_m": current_location.get("accuracy_m"),
                "location_observed_at": current_location.get("observed_at"),
                "preferred_station_id": data.get("preferred_station_id")
                or state.get("selected_station_id")
                or state.get("preferred_station_id"),
                "max_search_radius_km": state.get("max_search_radius_km") or 10,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tạo yêu cầu sạc")
        if error:
            return error
        request_id = uuid.UUID(str(result["data"]["id"]))
        return {
            "charging_request_id": request_id,
            "tool_result": result,
            "next_action": "optimize_charging_request",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def update_charging_request_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Update in place, or request approval when a physical session exists."""

    try:
        user_id, db = _runtime(state, config)
        request_id = state.get("charging_request_id")
        if request_id is None:
            raise ValueError("charging_request_id is required")
        data = state.get("extracted_data", {})
        changes = {
            key: data[key]
            for key in ("target_soc", "departure_time")
            if data.get(key) is not None
        }
        sessions_result = await get_active_charging_session.ainvoke(
            {"user_id": user_id, "db": db}
        )
        sessions_error = _tool_error(
            sessions_result, "Không thể kiểm tra phiên sạc của yêu cầu"
        )
        if sessions_error:
            return sessions_error
        matching_sessions = [
            item
            for item in sessions_result.get("data", [])
            if str(item.get("request_id")) == str(request_id)
        ]
        if matching_sessions:
            active = matching_sessions[0]
            if active.get("status") not in {"starting", "charging", "paused"}:
                return {
                    "error_code": "invalid_state",
                    "error_message": (
                        "Phiên sạc đã kết thúc cấp điện hoặc đang chờ rút đầu nối; "
                        "không thể sửa mục tiêu/deadline của yêu cầu này."
                    ),
                    "retryable": False,
                    "next_action": "handle_error",
                }
            proposed_value = {
                key: value.isoformat() if isinstance(value, datetime) else str(value)
                for key, value in changes.items()
            }
            return {
                "charging_session_id": uuid.UUID(str(active["id"])),
                "pending_action": {
                    "action_type": "reschedule",
                    "charging_session_id": str(active["id"]),
                    "proposed_value": proposed_value,
                    "current_power_kw": str(active.get("current_power_kw", "")),
                    "reason": "Người dùng yêu cầu cập nhật mục tiêu hoặc deadline của lịch đã xác nhận",
                },
                "next_action": "create_approval_request",
            }

        result = await update_charging_request.ainvoke(
            {
                "charging_request_id": request_id,
                "target_soc": changes.get("target_soc"),
                "departure_time": changes.get("departure_time"),
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể cập nhật yêu cầu sạc")
        if error:
            return error
        return {
            "tool_result": result,
            "next_action": "optimize_charging_request",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def optimize_charging_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Ask Smart Charging Service to optimize the current charging request."""

    try:
        user_id, db = _runtime(state, config)
        request_id = state.get("charging_request_id")
        if request_id is None:
            requests_result = await list_updatable_charging_requests.ainvoke(
                {"user_id": user_id, "db": db}
            )
            error = _tool_error(
                requests_result, "Không thể lấy yêu cầu sạc để tối ưu"
            )
            if error:
                return error
            candidates = _canonical_requests_by_vehicle(
                list(requests_result.get("data", []))
            )
            contextual_vehicle = state.get("vehicle_id")
            if contextual_vehicle is not None:
                candidates = [
                    item
                    for item in candidates
                    if str(item.get("vehicle_id")) == str(contextual_vehicle)
                ]
            latest = _latest_user_content(state).casefold().strip()
            compact = _compact_vehicle_text(latest)
            if len(candidates) > 1:
                matching: list[Mapping[str, Any]] = []
                if latest.isdigit() and 1 <= int(latest) <= len(candidates):
                    matching = [candidates[int(latest) - 1]]
                else:
                    for item in candidates:
                        compact_label = _compact_vehicle_text(_vehicle_label(item))
                        compact_plate = _compact_vehicle_text(
                            item.get("license_plate") or ""
                        )
                        if (
                            compact_plate
                            and (compact_plate in compact or compact in compact_plate)
                        ) or (
                            compact_label
                            and (compact_label in compact or compact in compact_label)
                        ):
                            matching.append(item)
                if len(matching) == 1:
                    candidates = matching
            if len(candidates) != 1:
                options = "\n".join(
                    f"{index}. {_vehicle_label(item)} – "
                    f"{item.get('license_plate') or 'chưa có biển số'}"
                    for index, item in enumerate(candidates, start=1)
                )
                return {
                    "error_code": (
                        "resource_not_found" if not candidates else "selection_required"
                    ),
                    "error_message": (
                        "Bạn chưa có yêu cầu sạc nào có thể tối ưu."
                        if not candidates
                        else "Hãy cho biết biển số hoặc mẫu xe cần tối ưu:\n" + options
                    ),
                    "retryable": False,
                    "missing_fields": ["charging_request_id"] if candidates else [],
                    "next_action": "handle_error",
                }
            request_id = uuid.UUID(str(candidates[0]["id"]))
        result = await recommend_verified_charging_request.ainvoke(
            {
                "charging_request_id": request_id,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tối ưu yêu cầu sạc")
        if error:
            return error
        offers = result.get("data", {}).get("offers", [])
        return {
            "charging_request_id": request_id,
            "optimization_result": result,
            "tool_result": result,
            "map_station_ids": [
                str(item["station_id"])
                for item in offers
                if item.get("station_id")
            ],
            "map_station_focus_id": (
                str(offers[0]["station_id"])
                if offers
                else None
            ),
            "verified_offers": [
                {
                    "id": item.get("id"),
                    "station_id": item.get("station_id"),
                    "station_name": item.get("station_name"),
                    "charger_code": item.get("charger_code"),
                    "connector_number": item.get("connector_number"),
                    "route_distance_km": item.get("route_distance_km"),
                    "travel_minutes": item.get("travel_minutes"),
                    "charging_start_at": item.get("charging_start_at"),
                    "completion_at": item.get("completion_at"),
                    "connector_max_power_kw": item.get("connector_max_power_kw"),
                    "operator_energy_cost": item.get("operator_energy_cost"),
                    "user_energy_fee": item.get("user_energy_fee"),
                    "economic_rank": item.get("economic_rank"),
                    "canonical_rank": item.get("canonical_rank"),
                    "currency": item.get("currency"),
                    "optimization_status": item.get("optimization_status"),
                    "verification_status": item.get("verification_status"),
                    "highest_proven_stage": item.get("highest_proven_stage"),
                    "evidence_refs": item.get("evidence_refs") or [],
                    "diagnostic_reasons": item.get("diagnostic_reasons") or [],
                    "routing_source": item.get("routing_source"),
                    "requested_target_soc": item.get("requested_target_soc"),
                    "expected_final_soc": item.get("expected_final_soc"),
                    "verified_energy_kwh": item.get("verified_energy_kwh"),
                    "is_partial_fulfillment": item.get(
                        "is_partial_fulfillment", False
                    ),
                    "source_version": item.get("source_version"),
                    "expires_at": item.get("expires_at"),
                }
                for item in offers
            ],
            "next_action": "explain_schedule",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def get_charging_schedule_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Load a specific schedule or the latest schedule for the current request."""

    try:
        user_id, db = _runtime(state, config)
        query = await _structured(
            state,
            config,
            SCHEDULE_QUERY_EXTRACTION_SYSTEM_PROMPT,
            ScheduleQueryExtraction,
        )
        include_history = query.scope == "history"
        result = await get_charging_schedule.ainvoke(
            {
                "charging_request_id": None if include_history else query.charging_request_id,
                "charging_schedule_id": None if include_history else query.charging_schedule_id,
                "include_history": include_history,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể lấy lịch sạc")
        if error:
            return error
        update: dict[str, Any] = {
            "tool_result": result,
            "optimization_result": result,
            "next_action": "explain_schedule",
        }
        result_data = result.get("data")
        if include_history or isinstance(result_data, list):
            return update
        request_id = uuid.UUID(str(result_data["request_id"]))
        update.update(
            {
                "charging_request_id": request_id,
                "charging_schedule_id": uuid.UUID(str(result_data["id"])),
            }
        )
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def find_nearby_stations_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Find active stations around the authenticated browser location."""

    try:
        location_update = await _manual_location_update(state)
        if (
            location_update is not None
            and location_update.get("current_location") is None
        ):
            return {
                **location_update,
                "messages": [
                    AIMessage(content=str(location_update["validation_message"]))
                ],
                "validation_message": None,
                "map_station_ids": [],
                "next_action": "wait_for_user",
            }
        location = (
            location_update.get("current_location")
            if location_update is not None
            else state.get("current_location")
        ) or {}
        latitude = location.get("latitude")
        longitude = location.get("longitude")
        if latitude is None or longitude is None:
            return {
                "messages": [
                    AIMessage(
                        content=(
                            "Mình chưa có vị trí để tìm trạm quanh đây. Bạn hãy "
                            "nhập địa chỉ, khu đô thị hoặc địa điểm gần bạn."
                        )
                    )
                ],
                "missing_fields": ["current_location_text"],
                "validation_message": None,
                "map_station_ids": [],
                "next_action": "wait_for_user",
            }
        extraction = await _structured(
            state,
            config,
            NEARBY_STATION_QUERY_EXTRACTION_SYSTEM_PROMPT,
            NearbyStationQueryExtraction,
        )
        radius = extraction.radius_km
        if radius is None:
            radius = Decimal(str(state.get("max_search_radius_km") or 10))
        user_id, db = _runtime(state, config)
        result = await find_nearby_charging_stations.ainvoke(
            {
                "latitude": latitude,
                "longitude": longitude,
                "radius_km": radius,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tìm trạm sạc quanh đây")
        if error:
            return error
        stations = result["data"]["stations"]
        station_ids = [str(item["id"]) for item in stations]
        if not stations:
            message = "Không tìm thấy trạm sạc đang hoạt động gần vị trí của bạn."
        else:
            lines = ["Các trạm gần đây, xếp theo khoảng cách:"]
            for index, item in enumerate(stations, start=1):
                distance = item.get("route_distance_km") or item.get("straight_line_distance_km")
                duration = item.get("route_duration_minutes")
                distance_text = f"{Decimal(str(distance)):.1f} km"
                duration_text = (
                    f", khoảng {Decimal(str(duration)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)} phút"
                    if duration is not None
                    else ""
                )
                route = distance_text + duration_text
                lines.append(
                    f"{index}. {item['name']} — {item['available_connectors']}/{item['total_connectors']} cổng trống, {route}."
                )
            lines.append("Mình đã làm nổi bật các trạm này trên bản đồ.")
            message = "\n".join(lines)
        update: dict[str, Any] = {
            "messages": [AIMessage(content=message)],
            "tool_result": result,
            "map_station_ids": station_ids,
            "map_station_focus_id": None,
            "missing_fields": [],
            "pending_location_confirmation": None,
            "next_action": "end",
        }
        if location_update is not None:
            update.update(location_update)
            update.update(
                missing_fields=[],
                validation_message=None,
                next_action="end",
            )
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def get_station_realtime_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Resolve one station and report its current connector/load state."""

    try:
        extraction = await _structured(
            state,
            config,
            STATION_INFORMATION_EXTRACTION_SYSTEM_PROMPT,
            StationInformationExtraction,
        )
        if extraction.station_id is None and not extraction.station_query:
            return {
                "messages": [AIMessage(content="Bạn muốn xem thông tin realtime của trạm nào? Hãy cho mình tên hoặc mã trạm.")],
                "missing_fields": ["station_query"],
                "next_action": "wait_for_user",
            }
        user_id, db = _runtime(state, config)
        result = await get_realtime_station_information.ainvoke(
            {
                "station_id": extraction.station_id,
                "station_query": extraction.station_query,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể lấy thông tin trạm sạc")
        if error:
            return error
        data = result["data"]
        station = data.get("station")
        candidates = data.get("candidates") or []
        if station is None:
            if candidates:
                options = "\n".join(
                    f"{index}. {item['name']} ({item['code']}) — {item.get('address') or 'chưa có địa chỉ'}"
                    for index, item in enumerate(candidates, start=1)
                )
                message = "Có nhiều trạm phù hợp. Hãy gửi lại tên hoặc mã trạm chính xác:\n" + options
            else:
                message = "Bạn muốn xem thông tin realtime của trạm nào? Hãy cho mình tên hoặc mã trạm."
            return {
                "messages": [AIMessage(content=message)],
                "missing_fields": ["station_query"],
                "next_action": "wait_for_user",
            }
        status = {
            "active": "đang hoạt động",
            "busy": "đang bận",
            "inactive": "đang tạm ngưng",
            "maintenance": "đang bảo trì",
            "draft": "ở trạng thái bản nháp",
        }.get(station["status"], station["status"])
        message = (
            f"{station['name']} ({station['code']}) hiện {status}, có "
            f"{station['available_connectors']}/{station['total_connectors']} cổng trống. "
            f"Địa chỉ: {station.get('address') or 'chưa cập nhật'}. "
            f"Dữ liệu cập nhật lúc {_display_schedule_time(station.get('updated_at'))}."
        )
        station_id = str(station["id"])
        return {
            "messages": [AIMessage(content=message)],
            "tool_result": result,
            "map_station_ids": [station_id],
            "map_station_focus_id": station_id,
            "preferred_station_id": uuid.UUID(station_id),
            "selected_station_id": uuid.UUID(station_id),
            "missing_fields": [],
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def get_directions_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Resolve a station and report a route from trusted user location."""

    try:
        location_update = await _manual_location_update(state)
        if location_update is not None and location_update.get("current_location") is None:
            return {
                **location_update,
                "messages": [AIMessage(content=str(location_update["validation_message"]))],
                "validation_message": None,
                "map_station_ids": [],
                "next_action": "wait_for_user",
            }
        location = (
            location_update.get("current_location")
            if location_update is not None
            else state.get("current_location")
        ) or {}
        if location.get("latitude") is None or location.get("longitude") is None:
            return {
                "messages": [AIMessage(content=(
                    "Mình cần vị trí hiện tại để chỉ đường và tính quãng đường. "
                    "Bạn hãy nhập địa chỉ, khu đô thị hoặc địa điểm gần bạn."
                ))],
                "missing_fields": ["current_location_text"],
                "validation_message": None,
                "map_station_ids": [],
                "next_action": "wait_for_user",
            }

        extraction = await _structured(
            state, config, STATION_INFORMATION_EXTRACTION_SYSTEM_PROMPT,
            StationInformationExtraction,
        )
        station_id = extraction.station_id or state.get("selected_station_id")
        if station_id is None and not extraction.station_query:
            return {
                "messages": [AIMessage(content="Bạn muốn mình chỉ đường tới trạm nào? Hãy cho mình tên hoặc mã trạm.")],
                "missing_fields": ["station_query"],
                "next_action": "wait_for_user",
            }
        user_id, db = _runtime(state, config)
        result = await get_realtime_station_information.ainvoke({
            "station_id": station_id,
            "station_query": extraction.station_query,
            "user_id": user_id,
            "db": db,
        })
        error = _tool_error(result, "Không thể tìm trạm cần chỉ đường")
        if error:
            return error
        station = result["data"].get("station")
        candidates = result["data"].get("candidates") or []
        if station is None:
            if candidates:
                options = "\n".join(
                    f"{index}. {item['name']} ({item['code']}) — {item.get('address') or 'chưa có địa chỉ'}"
                    for index, item in enumerate(candidates, start=1)
                )
                message = "Có nhiều trạm phù hợp. Hãy chọn đúng tên hoặc mã trạm:\n" + options
            else:
                message = "Bạn muốn mình chỉ đường tới trạm nào? Hãy cho mình tên hoặc mã trạm."
            return {"messages": [AIMessage(content=message)], "missing_fields": ["station_query"], "next_action": "wait_for_user"}

        route = (await RoutingService().matrix(
            (Decimal(str(location["latitude"])), Decimal(str(location["longitude"]))),
            [(Decimal(str(station["latitude"])), Decimal(str(station["longitude"])))],
        ))[0]
        distance = route.distance_km.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        duration = route.duration_minutes.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        source_note = "" if route.source == "mapbox_driving" else " (ước tính theo đường thẳng)"
        message = (
            f"Từ vị trí hiện tại đến {station['name']} ({station['code']}) khoảng "
            f"{distance} km và {duration} phút di chuyển{source_note}. "
            f"Địa chỉ trạm: {station.get('address') or 'chưa cập nhật'}. "
            "Mình đã mở trạm và tuyến đường trên bản đồ."
        )
        resolved_id = str(station["id"])
        update: dict[str, Any] = {
            "messages": [AIMessage(content=message)],
            "tool_result": {**result, "route": {"distance_km": str(route.distance_km), "duration_minutes": str(route.duration_minutes), "source": route.source}},
            "map_station_ids": [resolved_id],
            "map_station_focus_id": resolved_id,
            "selected_station_id": uuid.UUID(resolved_id),
            "missing_fields": [],
            "pending_location_confirmation": None,
            "next_action": "end",
        }
        if location_update is not None:
            update.update(location_update)
            update.update(missing_fields=[], validation_message=None, next_action="end")
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def extract_sensitive_action_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Extract a sensitive action and resolve its owned active session."""

    try:
        extraction = await _structured(state, config, SENSITIVE_ACTION_EXTRACTION_PROMPT, SensitiveActionExtraction)
        user_id, db = _runtime(state, config)
        sessions_result = await get_active_charging_session.ainvoke({"user_id": user_id, "db": db})
        error = _tool_error(sessions_result, "Không thể tìm phiên sạc đang chạy")
        if error:
            return error
        sessions = sessions_result.get("data", [])
        if extraction.charging_session_id is not None:
            sessions = [item for item in sessions if item["id"] == str(extraction.charging_session_id)]
        latest = _latest_user_content(state).casefold().strip()
        compact = "".join(character for character in latest if character.isalnum())
        if len(sessions) > 1:
            selected = []
            if latest.isdigit() and 1 <= int(latest) <= len(sessions):
                selected = [sessions[int(latest) - 1]]
            else:
                for item in sessions:
                    label = _vehicle_label(item).casefold()
                    plate = str(item.get("license_plate") or "").casefold()
                    compact_plate = "".join(
                        character for character in plate if character.isalnum()
                    )
                    if (label and label in latest) or (
                        compact_plate and compact_plate in compact
                    ):
                        selected.append(item)
            if len(selected) == 1:
                sessions = selected
        if len(sessions) != 1:
            options = "\n".join(
                f"{index}. {_vehicle_label(item)} – "
                f"{item.get('license_plate') or 'chưa có biển số'}"
                for index, item in enumerate(sessions, start=1)
            )
            return {
                "error_code": "active_session_not_resolved",
                "error_message": (
                    "Bạn đang có nhiều phiên sạc. Hãy gửi lại yêu cầu kèm biển số "
                    f"hoặc mẫu xe:\n{options}"
                    if sessions
                    else "Bạn không có phiên sạc nào đang chiếm trụ."
                ),
                "retryable": False,
                "next_action": "handle_error",
            }
        proposed_value = dict(extraction.proposed_value)
        if re.search(r"\b(rút|tháo|ngắt kết nối|trả trụ)\b", latest):
            proposed_value["unplug_after_stop"] = True
        if extraction.proposed_power_kw is not None:
            proposed_value["current_power_kw"] = str(extraction.proposed_power_kw)
        if extraction.action_type == "reduce_power" and "current_power_kw" not in proposed_value:
            raise ValueError("proposed_power_kw is required for reduce_power")
        if extraction.action_type == "reschedule" and not proposed_value:
            raise ValueError("proposed_value is required for reschedule")
        session_id = uuid.UUID(str(sessions[0]["id"]))
        pending_action = {
            "action_type": extraction.action_type,
            "charging_session_id": str(session_id),
            "proposed_value": proposed_value,
            "current_power_kw": str(sessions[0].get("current_power_kw", "")),
            "reason": extraction.reason or f"Người dùng yêu cầu {extraction.action_type}",
        }
        return {
            "charging_session_id": session_id,
            "pending_action": pending_action,
            "next_action": "create_approval_request",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def create_approval_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Create one pending approval before entering the interrupt node."""

    if state.get("approval_request_id") and state.get("awaiting_approval"):
        return {"next_action": "request_approval"}
    try:
        user_id, db = _runtime(state, config)
        action = state.get("pending_action") or {}
        result = await create_approval_request_tool.ainvoke(
            {
                "action_type": action["action_type"],
                "reason": action["reason"],
                "proposed_value": action.get("proposed_value", {}),
                "charging_session_id": action["charging_session_id"],
                "conversation_id": _configurable(config).get("thread_id"),
                "station_id": action.get("station_id"),
                "trigger_source": state.get("trigger_source", "user"),
                "trigger_reason": state.get("event_type"),
                "trigger_context": state.get("trigger_context"),
                "expires_at": action.get("expires_at"),
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tạo yêu cầu phê duyệt")
        if error:
            return error
        return {
            "approval_request_id": uuid.UUID(str(result["data"]["id"])),
            "tool_result": result,
            "awaiting_approval": True,
            "next_action": "request_approval",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def request_approval_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Pause the graph and resume only with a validated approve/reject decision."""

    del config
    action = state.get("pending_action") or {}
    action_type = action.get("action_type")
    proposed = action.get("proposed_value") or {}
    if action_type == "reduce_power":
        prefix = f"{action.get('reason')}. " if state.get("trigger_source") == "system" else ""
        message = (
            f"{prefix}Phiên đang sạc ở {action.get('current_power_kw')} kW. "
            f"Bạn có xác nhận giảm xuống {proposed.get('current_power_kw')} kW không?"
        )
    elif action_type == "stop_charging" and proposed.get("unplug_after_stop"):
        message = "Bạn có xác nhận rút đầu sạc, kết thúc phiên và trả trụ không?"
    elif action_type == "stop_charging" and action.get("cancel_schedule"):
        message = "Phiên sạc đang chạy. Bạn có xác nhận dừng phiên và hủy lịch sạc không?"
    elif action_type == "pause_charging":
        message = "Bạn có xác nhận tạm dừng phiên sạc đang chạy không?"
    elif action_type == "stop_charging":
        message = "Bạn có xác nhận dừng hẳn phiên sạc đang chạy không?"
    elif action_type == "reschedule":
        target = proposed.get("target_soc")
        departure = proposed.get("departure_time")
        details = []
        if target is not None:
            details.append(f"mức pin mục tiêu thành {target}%")
        if departure is not None:
            details.append(f"deadline thành {_display_schedule_time(departure)}")
        message = (
            "Lịch này đã được xác nhận hoặc đang có phiên sạc. "
            "Bạn có xác nhận " + " và ".join(details) + " không?"
        )
    else:
        message = "Hành động này cần bạn phê duyệt trước khi thực hiện."
    resume = ApprovalResume.model_validate(
        interrupt(
            {
                "kind": "approval_required",
                "action": action,
                "message": message,
            }
        )
    )
    return {
        "approval_decision": resume.decision,
        "approval_response_note": resume.response_note,
        "awaiting_approval": False,
        "next_action": "approve_action" if resume.decision == "approve" else "reject_action",
    }


async def cancel_charging_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Cancel the current user's charging request through the domain tool."""

    try:
        user_id, db = _runtime(state, config)
        request_id = state.get("charging_request_id")
        if request_id is None:
            raise ValueError("charging_request_id is required")
        sessions_result = await get_active_charging_session.ainvoke({"user_id": user_id, "db": db})
        sessions_error = _tool_error(sessions_result, "Không thể kiểm tra phiên sạc đang chạy")
        if sessions_error:
            return sessions_error
        matching_sessions = [
            item for item in sessions_result.get("data", []) if str(item.get("request_id")) == str(request_id)
        ]
        if matching_sessions and matching_sessions[0].get("status") != "starting":
            active = matching_sessions[0]
            if active.get("status") not in {"charging", "paused"}:
                return {
                    "error_code": "invalid_state",
                    "error_message": (
                        "Phiên đã dừng cấp điện hoặc đang chờ rút đầu nối. "
                        "Vui lòng kết thúc phiên và trả trụ thay vì hủy lịch."
                    ),
                    "retryable": False,
                    "next_action": "handle_error",
                }
            return {
                "charging_session_id": uuid.UUID(str(active["id"])),
                "pending_action": {
                    "action_type": "stop_charging",
                    "charging_session_id": str(active["id"]),
                    "proposed_value": {
                        "cancel_schedule": True,
                        "charging_request_id": str(request_id),
                        "charging_schedule_id": active.get("schedule_id"),
                    },
                    "current_power_kw": str(active.get("current_power_kw", "")),
                    "cancel_schedule": True,
                    "reason": "Người dùng yêu cầu hủy lịch có phiên sạc đang chạy",
                },
                "next_action": "create_approval_request",
            }
        result = await cancel_charging_request.ainvoke(
            {
                "charging_request_id": request_id,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể hủy yêu cầu sạc")
        if error:
            return error
        return {"tool_result": result, "next_action": "action_response"}
    except Exception as exc:
        return _unexpected_error(exc)


async def approve_action_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Approve the pending approval request referenced by AgentState."""

    return await _approval_action_node(state, config, approve=True)


async def reject_action_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Reject the pending approval request referenced by AgentState."""

    return await _approval_action_node(state, config, approve=False)


async def _approval_action_node(
    state: AgentState,
    config: Optional[RunnableConfig],
    *,
    approve: bool,
) -> dict[str, Any]:
    try:
        user_id, db = _runtime(state, config)
        approval_id = state.get("approval_request_id")
        if approval_id is None:
            raise ValueError("approval_request_id is required")
        selected_tool = approve_action if approve else reject_action
        result = await selected_tool.ainvoke(
            {
                "approval_request_id": approval_id,
                "response_note": state.get("approval_response_note"),
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể xử lý yêu cầu phê duyệt")
        if error:
            return error
        return {"tool_result": result, "next_action": "action_response"}
    except Exception as exc:
        return _unexpected_error(exc)


async def general_response_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Answer a general EV-charging question without invoking mutation tools."""

    try:
        user_request = _latest_user_content(state).casefold()
        offers = state.get("verified_offers") or []
        explanation_markers = (
            "tại sao",
            "vì sao",
            "lý do",
            "giải thích",
            "không chọn",
            "why",
        )
        if offers and any(marker in user_request for marker in explanation_markers):
            offer = offers[0]
            reasons = [
                "solver đã tìm được lịch đáp ứng các ràng buộc cứng",
                "verifier đã kiểm tra lại phân bổ",
            ]
            if offer.get("travel_minutes") is not None:
                reasons.append(
                    f"thời gian đi theo {offer.get('routing_source') or 'nguồn tuyến đường đã xác minh'} "
                    f"là {offer['travel_minutes']} phút"
                )
            if offer.get("canonical_rank") == 1:
                reasons.append("phương án đứng đầu theo xếp hạng cân bằng của M3")
            if offer.get("economic_rank") == 1:
                reasons.append("phương án đứng đầu theo chi phí trong cùng snapshot")
            diagnostics = offer.get("diagnostic_reasons") or []
            diagnostic_labels = {
                "ARRIVAL_NOT_BEFORE_DEADLINE": "không thể đến trạm trước giờ lấy xe",
                "CANDIDATE_PROVEN_INFEASIBLE": "không đủ thời gian hoặc công suất để đáp ứng yêu cầu",
                "EXISTING_OBLIGATIONS_INFEASIBLE": "phải bảo vệ các lịch sạc đã cam kết",
                "TIME_LIMIT_UNRESOLVED": "chưa đủ thời gian tính toán để kết luận",
                "SOLVER_ERROR": "chưa thể kiểm tra an toàn tại thời điểm này",
                "INVALID_SOLVER_RESULT": "kết quả không vượt qua bước kiểm tra an toàn",
                "NO_ELIGIBLE_TARGET_STATION": "không có trạm đích phù hợp",
            }
            diagnostic_text = (
                " Các phương án khác không được ưu tiên vì "
                + ", ".join(
                    diagnostic_labels.get(item, "chưa đủ bằng chứng để đề xuất")
                    for item in diagnostics
                )
                + "."
                if diagnostics
                else " Các phương án còn lại xếp sau theo thời gian đi, hoàn thành hoặc chi phí."
            )
            return {
                "messages": [
                    AIMessage(
                        content=(
                            f"Mình đề xuất {offer.get('station_name') or 'trạm này'} vì "
                            + "; ".join(reasons)
                            + "."
                            + diagnostic_text
                            + " Đây vẫn là offer chưa ràng buộc; hệ thống sẽ tái kiểm tra trước khi tạo lịch."
                        )
                    )
                ],
                "next_action": "end",
            }
        response = await _llm(config).ainvoke(
            _messages(
                state,
                """Bạn là trợ lý sạc xe điện. Hãy trả lời ngắn gọn, chính xác câu hỏi
chung của người dùng. Không suy đoán dữ liệu backend và không tuyên bố đã thực hiện
bất kỳ hành động nào nếu không có kết quả tool đáng tin cậy. Luôn trả lời bằng
tiếng Việt tự nhiên; không trả JSON, tên field, mã lỗi hay exception thô.""",
            )
        )
        return {
            "messages": [AIMessage(content=_content(response))],
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def unknown_response_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Ask the user to clarify an unsupported or uncertain intent."""

    del state, config
    return {
        "messages": [
            AIMessage(
                content=(
                    "Mình chưa xác định được yêu cầu của bạn. Bạn muốn tạo yêu cầu "
                    "sạc, xem lịch, hủy yêu cầu hay phê duyệt một hành động?"
                )
            )
        ],
        "next_action": "end",
    }


async def action_response_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Confirm a successful cancel or approval action using trusted tool data."""

    del config
    result = state.get("tool_result") or {}
    data = result.get("data", {})
    status = data.get("status")
    message = "Thao tác đã được thực hiện thành công."
    if status == "cancelled" and state.get("pending_action"):
        message = (
            "Agent đã kiểm tra lại dữ liệu thời gian thực và không áp dụng thay đổi "
            "vì phương án không còn cần thiết hoặc không còn bảo đảm cam kết."
        )
    elif status == "cancelled":
        message = "Yêu cầu sạc đã được hủy thành công."
    elif status == "approved":
        action = state.get("pending_action") or {}
        action_type = action.get("action_type")
        proposed = action.get("proposed_value") or {}
        if action_type == "reduce_power":
            message = (
                f"Đã giảm công suất từ {action.get('current_power_kw')} kW xuống {proposed.get('current_power_kw')} kW."
            )
        elif action_type == "pause_charging":
            message = "Đã tạm dừng phiên sạc."
        elif action_type == "stop_charging" and proposed.get("unplug_after_stop"):
            message = "Đã rút đầu sạc, kết thúc phiên và trả trụ."
        elif action_type == "stop_charging" and action.get("cancel_schedule"):
            message = "Đã dừng phiên sạc và hủy lịch sạc."
        elif action_type == "stop_charging":
            message = "Đã dừng phiên sạc."
        elif action_type == "reschedule":
            message = "Đã cập nhật yêu cầu sạc mà không hủy hoặc tạo yêu cầu mới."
        else:
            message = "Yêu cầu phê duyệt đã được chấp thuận."
    elif status == "rejected":
        message = "Yêu cầu phê duyệt đã bị từ chối."
    return {"messages": [AIMessage(content=message)], "next_action": "end"}


async def explain_schedule_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Turn trusted schedule data into a concise natural-language explanation."""

    try:
        backend_result = state.get("optimization_result") or state.get("tool_result")
        if not backend_result:
            raise ValueError("Charging schedule data is required")
        localized_result = _localize_schedule_timestamps(backend_result)
        user_request = _latest_user_content(state)
        result_data = localized_result.get("data", {})
        if (
            isinstance(result_data, Mapping)
            and result_data.get("decision_engine") == "verified_m3_m4"
        ):
            offers = result_data.get("offers", [])
            descriptions = []
            for offer in offers:
                lines = [
                    f"{offer.get('station_name') or 'Trạm sạc'}",
                    f"Khoảng cách: {offer.get('route_distance_km')} km, khoảng {offer.get('travel_minutes')} phút",
                    (
                        f"Thời gian sạc: {_display_schedule_time(offer.get('charging_start_at'))} – "
                        f"{_display_schedule_time(offer.get('completion_at'))}"
                    ),
                ]
                if offer.get("connector_max_power_kw") is not None:
                    lines.append(f"Công suất trụ: {offer.get('connector_max_power_kw')} kW")
                if offer.get("user_energy_fee") is not None:
                    lines.append(
                        f"Chi phí dự kiến: {Decimal(str(offer['user_energy_fee'])):,.0f} đồng"
                    )
                descriptions.append(lines)
            message = "Các trạm sạc phù hợp:\n\n" + "\n\n".join(
                f"{index}. {lines[0]}\n" + "\n".join(
                    f"   - {line}" for line in lines[1:]
                )
                for index, lines in enumerate(descriptions, start=1)
            )
            partial = next(
                (
                    offer
                    for offer in offers
                    if offer.get("is_partial_fulfillment")
                ),
                None,
            )
            if partial is not None:
                message = (
                    f"Không thể đạt {partial.get('requested_target_soc')}% trước thời điểm lấy xe. "
                    f"Mình đã tìm phương án sạc một phần cao nhất được solver xác minh, "
                    f"dự kiến đạt khoảng {partial.get('expected_final_soc')}%.\n\n"
                    + message
                )
            message += (
                "\n\nCác phương án trên đã được kiểm tra theo tuyến đường và trạng thái trạm hiện tại. "
                "Chọn “Xem trên bản đồ” để xem chi tiết và chốt trạm."
            )
            return {
                "messages": [AIMessage(content=message)],
                "next_action": "end",
            }
        if isinstance(result_data, list):
            if not result_data:
                return {
                    "messages": [AIMessage(content="Bạn hiện không có lịch sạc nào đang hoạt động hoặc sắp tới.")],
                    "next_action": "end",
                }
            lines = ["Các lịch sạc đang hoạt động hoặc sắp tới của bạn:"]
            status_labels = {
                "proposed": "đang chờ bạn chọn trạm",
                "confirmed": "đã xác nhận và đang chờ đến giờ sạc",
                "active": "đang sạc",
                "completed": "đã hoàn tất",
                "superseded": "đã được thay bằng lịch mới",
                "cancelled": "đã hủy",
            }
            for index, schedule in enumerate(result_data, start=1):
                active_session = schedule.get("active_session")
                if isinstance(active_session, Mapping):
                    session_status = {
                        "starting": "Đã đặt trước, chưa bắt đầu sạc",
                        "charging": "Đang sạc",
                        "paused": "Đang tạm dừng",
                        "charge_finished": "Đã đầy pin, đang chờ rút sạc",
                        "stopped": "Đã dừng, đang chờ rút sạc",
                        "failed": "Phiên sạc gặp lỗi, xe vẫn đang cắm",
                    }.get(str(active_session.get("status", "")), "Đang giữ cổng")
                    station = active_session.get("station_name") or "trạm chưa xác định"
                    charger = _public_equipment_label(
                        active_session.get("charger_name")
                        or active_session.get("charger_code"),
                        "trụ chưa xác định",
                    )
                    connector = active_session.get("connector_number")
                    connector_text = f", cổng {connector}" if connector is not None else ""
                    started = _display_schedule_time(active_session.get("started_at") or active_session.get("plugged_at"))
                    completion = _display_schedule_time(active_session.get("estimated_completion_at"))
                    current_soc = active_session.get("current_soc")
                    power = active_session.get("current_power_kw")
                    total = _display_money(active_session.get("estimated_current_total"))
                    energy_fee = _display_money(active_session.get("energy_fee"))
                    idle_fee = _display_money(active_session.get("idle_fee"))
                    rate = _display_money(active_session.get("energy_rate_vnd_per_kwh"))
                    lines.append(
                        f"{index}. {session_status} tại {station}, trụ {charger}{connector_text}; "
                        f"bắt đầu {started}, pin hiện tại {current_soc}%, công suất {power} kW, "
                        f"dự kiến đầy lúc {completion}. Tổng tạm tính {total} VNĐ "
                        f"(tiền điện {energy_fee} VNĐ, phí dịch vụ {idle_fee} VNĐ; đơn giá {rate} VNĐ/kWh)."
                    )
                    continue
                start = _display_schedule_time(schedule.get("planned_start_time"))
                end = _display_schedule_time(schedule.get("planned_end_time"))
                raw_status = str(schedule.get("status", ""))
                status = status_labels.get(raw_status, "trạng thái chưa xác định")
                target = schedule.get("expected_final_soc")
                cost = schedule.get("expected_cost")
                details = f"{start}–{end}, mục tiêu {target}%, tổng dự kiến {cost} VNĐ"
                lines.append(f"{index}. {status}: {details}.")
            return {
                "messages": [AIMessage(content="\n".join(lines))],
                "next_action": "end",
            }
        active_session = result_data.get("active_session") if isinstance(result_data, Mapping) else None
        if isinstance(active_session, Mapping):
            status = str(active_session.get("status", ""))
            power = active_session.get("current_power_kw")
            status_text = {
                "starting": "đang khởi động",
                "charging": "đang sạc",
                "paused": "đang tạm dừng",
                "charge_finished": "đã đầy pin và đang chờ rút sạc",
                "stopped": "đã dừng và đang chờ rút sạc",
                "failed": "gặp lỗi nhưng xe vẫn đang cắm",
            }.get(status, status)
            current_soc = active_session.get("current_soc")
            total = active_session.get("estimated_current_total")
            station = active_session.get("station_name")
            charger = _public_equipment_label(
                active_session.get("charger_name")
                or active_session.get("charger_code"),
                "",
            )
            connector = active_session.get("connector_number")
            started = _display_schedule_time(active_session.get("started_at") or active_session.get("plugged_at"))
            completion = _display_schedule_time(active_session.get("estimated_completion_at"))
            details = []
            if current_soc is not None:
                details.append(f"SoC {current_soc}%")
            if power is not None:
                details.append(f"công suất {power} kW")
            if total is not None:
                details.append(f"tổng tạm tính {total} VNĐ")
                if "energy_fee" in active_session or "idle_fee" in active_session:
                    details.append(
                        f"tiền điện {_display_money(active_session.get('energy_fee'))} VNĐ, "
                        f"phí dịch vụ {_display_money(active_session.get('idle_fee'))} VNĐ"
                    )
            answer = f"Xe hiện {status_text}"
            has_live_context = False
            if station:
                answer += f" tại {station}"
                has_live_context = True
            if charger:
                answer += f", trụ {charger}"
                has_live_context = True
            if connector is not None:
                answer += f", cổng {connector}"
                has_live_context = True
            if active_session.get("started_at") or active_session.get("plugged_at"):
                answer += f"; bắt đầu {started}"
                has_live_context = True
            if active_session.get("estimated_completion_at"):
                answer += f", dự kiến đầy lúc {completion}"
                has_live_context = True
            if details:
                answer += ("; " if has_live_context else " với ") + ", ".join(details)
            return {
                "messages": [AIMessage(content=answer + ".")],
                "next_action": "end",
            }
        explanation_input = {
            "user_request": user_request,
            "backend_result": localized_result,
            "requested_target_soc": state.get("extracted_data", {}).get("target_soc"),
        }
        response = await _llm(config).ainvoke(
            [
                SystemMessage(
                    content=(
                        f"{SCHEDULE_EXPLANATION_SYSTEM_PROMPT}\n\n"
                        f"Các timestamp đầu vào đã được đổi sang {APP_TIMEZONE_NAME}. "
                        "Hiển thị trực tiếp ngày giờ địa phương, không nhắc tên múi giờ. "
                        "Mặc định trả lời tự nhiên trong tối đa 3 câu, không dùng tiêu đề, "
                        "không liệt kê từng slot. Chỉ trình bày chi tiết khi user_request "
                        "yêu cầu rõ là muốn xem chi tiết. "
                        "Nếu backend_result.data.active_session tồn tại thì phiên đang "
                        "thực sự hoạt động: dùng status, current_soc, current_power_kw và "
                        "estimated_current_total của session; chỉ nói tổng tiền, không "
                        "liệt kê giá theo từng giờ; "
                        "không suy trạng thái thực tế từ giờ kế hoạch. "
                        "So sánh expected_final_soc với requested_target_soc. Nếu bằng "
                        "hoặc cao hơn mục tiêu thì phải nói mục tiêu được đáp ứng; không "
                        "được tuyên bố chỉ sạc một phần. "
                        "Không tự tính hoặc suy diễn "
                        "thời lượng, số slot hay dữ liệu tổng hợp nếu backend không cung cấp."
                    )
                ),
                HumanMessage(content=json.dumps(explanation_input, ensure_ascii=False, default=str)),
            ]
        )
        answer = _content(response)
        reason = (
            result_data.get("optimization_reason", {})
            if isinstance(result_data, Mapping)
            else {}
        )
        recommendations = reason.get("station_recommendations", [])
        if (
            state.get("selected_station_id") is not None
            and len(recommendations) == 1
            and not reason.get("preferred_station_fallback_used")
        ):
            station_name = str(recommendations[0].get("station_name") or "").strip()
            if station_name and station_name.casefold() not in answer.casefold():
                answer = f"Trạm được chọn là {station_name}. {answer}"
        if recommendations:
            station_lines = []
            for index, item in enumerate(recommendations, start=1):
                charger_name = _public_equipment_label(
                    item.get("charger_name")
                    or item.get("charger_code")
                    or "trụ sạc"
                )
                charger_power = (
                    item.get("connector_max_power_kw")
                    or item.get("max_planned_power_kw")
                )
                effective_power = item.get("max_planned_power_kw")
                power_text = f"{charger_power} kW"
                if (
                    effective_power is not None
                    and charger_power is not None
                    and Decimal(str(effective_power)) != Decimal(str(charger_power))
                ):
                    power_text += f", công suất dự kiến {effective_power} kW"
                station_lines.append(
                    f"{index}. {item.get('station_name') or 'Trạm sạc'} — "
                    f"trụ {charger_name} ({power_text})"
                )
            answer += "\nCác trạm/trụ đề xuất:\n" + "\n".join(station_lines)

        requested_target = reason.get("requested_target_soc") or state.get(
            "extracted_data", {}
        ).get("target_soc")
        expected_final = (
            result_data.get("expected_final_soc")
            if isinstance(result_data, Mapping)
            else None
        )
        if reason.get("is_partial_fulfillment") and expected_final is not None:
            answer += (
                f"\nDo thời gian còn lại không đủ để đạt {requested_target}%, "
                "đây là phương án công suất cao nhất khả dụng và dự kiến đạt "
                f"tối đa {expected_final}%."
            )
        if reason.get("deadline_urgent"):
            route_duration = (
                result_data.get("route_duration_minutes")
                if isinstance(result_data, Mapping)
                else None
            )
            if route_duration is not None:
                answer += (
                    "\nDeadline rất gấp; hãy xác nhận lịch và di chuyển tới trạm "
                    f"ngay (dự kiến khoảng {route_duration} phút), sau đó cắm sạc."
                )
            else:
                answer += (
                    "\nDeadline rất gấp; hãy xác nhận lịch và cắm sạc ngay để "
                    "đạt mức pin cao nhất có thể."
                )
        if reason.get("radius_fallback_used"):
            answer += (
                "\nKhông có trụ tương thích đang trống trong bán kính ưu tiên, "
                "nên hệ thống đã mở rộng tìm kiếm đến phương án khả dụng tốt nhất."
            )
        if reason.get("preferred_station_fallback_used"):
            answer += (
                "\nTrạm bạn chọn hiện không có trụ phù hợp khả dụng cho yêu cầu "
                "này, nên hệ thống mới hiển thị các phương án thay thế."
            )
        return {
            "messages": [AIMessage(content=answer)],
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


def _display_schedule_time(value: Any) -> str:
    if not value:
        return "chưa xác định"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    return ensure_app_timezone(parsed).strftime("%H:%M %d/%m/%Y")


def _display_money(value: Any) -> str:
    if value is None:
        return "0"
    try:
        return f"{Decimal(str(value)):,.0f}".replace(",", ".")
    except Exception:
        return str(value)


async def handle_error_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Convert domain/backend errors into a safe, actionable user response."""

    del config
    code = state.get("error_code") or "unknown_error"
    detail = state.get("error_message")
    normalized_detail = (detail or "").casefold()
    exact_messages = {
        "at least one charger is required": (
            "Hiện chưa tìm thấy trụ sạc phù hợp với vị trí, bán kính và yêu cầu "
            "của bạn. Bạn có thể mở rộng bán kính tìm kiếm hoặc bỏ trạm ưu tiên."
        ),
        "departure_time must be in the future": (
            "Thời điểm cần xe phải nằm trong tương lai. Bạn muốn lấy xe vào lúc nào?"
        ),
        "departure_time must be after earliest_start_time": (
            "Thời điểm cần xe phải sau thời điểm bắt đầu sớm nhất. "
            "Bạn muốn lấy xe vào lúc nào?"
        ),
        "charging request not found": "Không tìm thấy yêu cầu sạc phù hợp của bạn.",
        "charging request can no longer be edited": (
            "Yêu cầu sạc này đã kết thúc nên không thể chỉnh sửa thêm."
        ),
        "charging request can no longer be cancelled": (
            "Yêu cầu sạc này đã kết thúc nên không thể hủy thêm."
        ),
        "target_soc must exceed current_soc": (
            "Mức pin mục tiêu phải cao hơn mức pin hiện tại."
        ),
        "invalid charging window": (
            "Khoảng thời gian sạc chưa hợp lệ. Thời điểm cần xe phải sau thời điểm bắt đầu."
        ),
    }
    known_messages = {
        "resource_not_found": "Không tìm thấy dữ liệu phù hợp hoặc bạn không có quyền truy cập.",
        "vehicle_not_found": "Bạn chưa có xe đang hoạt động trong hệ thống.",
        "business_rule_violation": "Yêu cầu chưa đáp ứng điều kiện để xử lý. Vui lòng kiểm tra lại thông tin sạc.",
        "invalid_state": "Thao tác này không còn phù hợp với trạng thái sạc hiện tại.",
        "conflict": "Yêu cầu đang xung đột với một hoạt động sạc khác của xe.",
        "active_session_not_resolved": "Không xác định được phiên sạc đang hoạt động cần thao tác.",
        "validation_error": "Thông tin cung cấp chưa hợp lệ. Vui lòng kiểm tra lại.",
        "invalid_optimization_input": "Chưa có đủ dữ liệu hợp lệ để tối ưu lịch sạc.",
        "infeasible_schedule": "Hiện chưa thể tạo lịch đáp ứng đầy đủ yêu cầu của bạn. Hãy thử nới thời gian hoặc chọn trạm khác.",
        "verification_unresolved": (
            "Bộ tối ưu chưa kịp xác minh phương án sạc an toàn. "
            "Vui lòng thử lại sau ít phút."
        ),
        "proven_infeasible": (
            "Solver đã xác minh rằng các ràng buộc hiện tại không thể được đáp ứng. "
            "Bạn có thể nới deadline, giảm mức pin mục tiêu hoặc chọn trạm khác."
        ),
        "stale_decision": (
            "Phương án này đã hết hiệu lực vì trạng thái mạng có thể đã thay đổi. "
            "Hãy yêu cầu Agent tạo recommendation mới."
        ),
        "revalidation_required": (
            "Phương án cũ không còn vượt qua bước tái kiểm tra nên chưa có lịch nào được tạo. "
            "Hãy chọn một offer mới đã được xác minh."
        ),
        "optimizer_constraint_violation": ("Optimizer gặp lỗi ràng buộc nội bộ. Vui lòng thử lại sau."),
        "optimization_error": "Không thể tối ưu lịch sạc lúc này.",
        "internal_error": "Hệ thống đang gặp sự cố tạm thời. Vui lòng thử lại sau.",
        "node_error": "Không thể tiếp tục xử lý yêu cầu lúc này. Vui lòng thử lại.",
        "selection_required": detail or "Hãy chọn xe hoặc yêu cầu sạc cần xử lý.",
    }
    message = exact_messages.get(normalized_detail) or known_messages.get(
        code, "Không thể xử lý yêu cầu lúc này. Vui lòng thử lại."
    )
    if detail and re.search(r"[À-ỹĐđ]", detail) and code not in {
        "internal_error",
        "node_error",
    }:
        message = detail
    return {
        "messages": [AIMessage(content=message)],
        "next_action": "wait_for_user" if code == "selection_required" else "end",
    }


__all__: Sequence[str] = (
    "action_response_node",
    "approve_action_node",
    "ask_cancel_charging_request_information_node",
    "ask_missing_information_node",
    "ask_charging_request_update_information_node",
    "cancel_charging_request_node",
    "classify_intent_node",
    "create_charging_request_node",
    "create_approval_request_node",
    "explain_schedule_node",
    "extract_charging_request_node",
    "extract_charging_request_update_node",
    "extract_sensitive_action_node",
    "find_nearby_stations_node",
    "general_response_node",
    "get_charging_schedule_node",
    "get_station_realtime_node",
    "handle_error_node",
    "list_user_vehicles_node",
    "optimize_charging_request_node",
    "reject_action_node",
    "request_approval_node",
    "resolve_cancel_charging_request_node",
    "resolve_charging_request_update_node",
    "resolve_vehicle_node",
    "unknown_response_node",
    "update_charging_request_node",
    "validate_charging_request_update_node",
    "validate_required_data_node",
)

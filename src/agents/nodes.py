import json
import uuid
from collections.abc import Mapping, Sequence
from typing import Any, Protocol, TypeVar, cast

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.prompts import (
    CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT,
    INTENT_CLASSIFICATION_SYSTEM_PROMPT,
    MISSING_INFORMATION_SYSTEM_PROMPT,
    SCHEDULE_EXPLANATION_SYSTEM_PROMPT,
)
from src.agents.schemas import (
    ApprovalResume,
    ChargingRequestExtraction,
    IntentClassification,
    SensitiveActionExtraction,
)
from src.agents.state import AgentState
from src.agents.tools import (
    approve_action,
    cancel_charging_request,
    create_charging_request,
    get_active_charging_session,
    get_charging_schedule,
    get_vehicle,
    list_user_vehicles,
    optimize_charging_request,
    reject_action,
)
from src.agents.tools import (
    create_approval_request as create_approval_request_tool,
)
from src.services.base import utc_now

REQUIRED_CHARGING_FIELDS = (
    "vehicle_id",
    "current_soc",
    "target_soc",
    "departure_time",
)

SENSITIVE_ACTION_EXTRACTION_PROMPT = """Trích xuất action nhạy cảm mà người dùng
muốn áp dụng cho phiên sạc đang chạy. Chỉ hỗ trợ reduce_power, pause_charging,
stop_charging và reschedule. Không tự tạo session ID hay giá trị đề xuất. Với
reduce_power phải trích xuất proposed_power_kw. Dữ liệu reschedule đặt trong
proposed_value. Chỉ trả structured output theo schema."""


class SupportsLLM(Protocol):
    def with_structured_output(
        self, schema: type[BaseModel], **kwargs: Any
    ) -> "SupportsLLM": ...

    async def ainvoke(self, input: Any, **kwargs: Any) -> Any: ...


SchemaT = TypeVar("SchemaT", bound=BaseModel)


def _configurable(config: RunnableConfig | None) -> Mapping[str, Any]:
    if not config:
        return {}
    value = config.get("configurable", {})
    return value if isinstance(value, Mapping) else {}


def _llm(config: RunnableConfig | None) -> SupportsLLM:
    llm = _configurable(config).get("llm")
    if llm is None:
        raise RuntimeError("Agent LLM is not configured")
    return cast(SupportsLLM, llm)


def _runtime(
    state: AgentState, config: RunnableConfig | None
) -> tuple[uuid.UUID, AsyncSession]:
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
            messages.append(
                AIMessage(content=content)
                if role == "assistant"
                else HumanMessage(content=content)
            )
        else:
            messages.append(HumanMessage(content=str(message)))
    return messages


async def _structured(
    state: AgentState,
    config: RunnableConfig | None,
    prompt: str,
    schema: type[SchemaT],
) -> SchemaT:
    result = await _llm(config).with_structured_output(
        schema,
        method="function_calling",
    ).ainvoke(_messages(state, prompt))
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


def _tool_error(result: Any, fallback: str) -> dict[str, Any] | None:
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
    return {
        "error_code": "node_error",
        "error_message": str(exc),
        "retryable": True,
        "next_action": "handle_error",
    }


async def classify_intent_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Classify the latest user request and store its supported intent."""

    try:
        classification = await _structured(
            state,
            config,
            INTENT_CLASSIFICATION_SYSTEM_PROMPT,
            IntentClassification,
        )
        return {
            "intent": classification.intent,
            "error_code": None,
            "error_message": None,
            "retryable": False,
            "next_action": classification.intent,
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def extract_charging_request_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Extract only explicitly supplied charging-request fields from conversation."""

    try:
        current_time = utc_now()
        extraction_prompt = (
            f"{CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT}\n\n"
            f"Thời điểm hiện tại của hệ thống là {current_time.isoformat()} (UTC). "
            "Hãy dùng chính mốc này để diễn giải hôm nay, tối nay, ngày mai và "
            "mọi thời gian tương đối. departure_time phải kèm múi giờ UTC."
        )
        extraction = await _structured(
            state,
            config,
            extraction_prompt,
            ChargingRequestExtraction,
        )
        extracted = dict(state.get("extracted_data", {}))
        extracted.update(extraction.model_dump(exclude_none=True))
        update: dict[str, Any] = {
            "extracted_data": extracted,
            "next_action": "resolve_vehicle",
        }
        if extraction.vehicle_id is not None:
            update["vehicle_id"] = extraction.vehicle_id
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def resolve_vehicle_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Resolve the user's vehicle without guessing when multiple choices exist."""

    try:
        user_id, db = _runtime(state, config)
        extracted = dict(state.get("extracted_data", {}))
        candidate = state.get("vehicle_id") or extracted.get("vehicle_id")

        if candidate is not None:
            result = await get_vehicle.ainvoke(
                {"vehicle_id": candidate, "user_id": user_id, "db": db}
            )
            error = _tool_error(result, "Không thể xác định xe")
            if error:
                return error
            vehicle_id = uuid.UUID(str(result["data"]["id"]))
            extracted["vehicle_id"] = vehicle_id
            return {
                "vehicle_id": vehicle_id,
                "extracted_data": extracted,
                "next_action": "validate_required_data",
            }

        result = await list_user_vehicles.ainvoke(
            {"active_only": True, "user_id": user_id, "db": db}
        )
        error = _tool_error(result, "Không thể lấy danh sách xe")
        if error:
            return error
        vehicles = result.get("data", [])
        if len(vehicles) == 1:
            vehicle_id = uuid.UUID(str(vehicles[0]["id"]))
            extracted["vehicle_id"] = vehicle_id
            return {
                "vehicle_id": vehicle_id,
                "extracted_data": extracted,
                "next_action": "validate_required_data",
            }
        if not vehicles:
            return {
                "error_code": "vehicle_not_found",
                "error_message": "Bạn chưa có xe đang hoạt động trong hệ thống.",
                "retryable": False,
                "next_action": "handle_error",
            }
        return {
            "extracted_data": extracted,
            "missing_fields": ["vehicle_id"],
            "tool_result": {"ok": True, "data": vehicles},
            "next_action": "ask_missing_information",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def validate_required_data_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Check orchestration-level presence only; domain validation stays in services."""

    del config
    extracted = dict(state.get("extracted_data", {}))
    if state.get("vehicle_id") is not None:
        extracted["vehicle_id"] = state["vehicle_id"]
    missing = [field for field in REQUIRED_CHARGING_FIELDS if extracted.get(field) is None]
    return {
        "extracted_data": extracted,
        "missing_fields": missing,
        "next_action": "ask_missing_information" if missing else "create_charging_request",
    }


async def ask_missing_information_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Ask a concise follow-up containing only fields still required."""

    try:
        missing = state.get("missing_fields", [])
        vehicle_options = (state.get("tool_result") or {}).get("data", [])
        context = HumanMessage(
            content=json.dumps(
                {"missing_fields": missing, "vehicle_options": vehicle_options},
                ensure_ascii=False,
                default=str,
            )
        )
        response = await _llm(config).ainvoke(
            [SystemMessage(content=MISSING_INFORMATION_SYSTEM_PROMPT), context]
        )
        return {
            "messages": [AIMessage(content=_content(response))],
            "next_action": "wait_for_user",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def create_charging_request_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Call the charging-request tool after required data has been collected."""

    try:
        user_id, db = _runtime(state, config)
        data = state.get("extracted_data", {})
        result = await create_charging_request.ainvoke(
            {
                "vehicle_id": data["vehicle_id"],
                "current_soc": data["current_soc"],
                "target_soc": data["target_soc"],
                "departure_time": data["departure_time"],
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


async def optimize_charging_request_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Ask Smart Charging Service to optimize the current charging request."""

    try:
        user_id, db = _runtime(state, config)
        request_id = state.get("charging_request_id")
        if request_id is None:
            raise ValueError("charging_request_id is required")
        result = await optimize_charging_request.ainvoke(
            {
                "charging_request_id": request_id,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tối ưu yêu cầu sạc")
        if error:
            return error
        schedule_id = uuid.UUID(str(result["data"]["id"]))
        return {
            "charging_schedule_id": schedule_id,
            "optimization_result": result,
            "tool_result": result,
            "next_action": "explain_schedule",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def get_charging_schedule_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Load a specific schedule or the latest schedule for the current request."""

    try:
        user_id, db = _runtime(state, config)
        result = await get_charging_schedule.ainvoke(
            {
                "charging_request_id": state.get("charging_request_id"),
                "charging_schedule_id": state.get("charging_schedule_id"),
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể lấy lịch sạc")
        if error:
            return error
        return {
            "charging_schedule_id": uuid.UUID(str(result["data"]["id"])),
            "tool_result": result,
            "optimization_result": result,
            "next_action": "explain_schedule",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def extract_sensitive_action_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Extract a sensitive action and resolve its owned active session."""

    try:
        extraction = await _structured(
            state, config, SENSITIVE_ACTION_EXTRACTION_PROMPT, SensitiveActionExtraction
        )
        user_id, db = _runtime(state, config)
        sessions_result = await get_active_charging_session.ainvoke(
            {"user_id": user_id, "db": db}
        )
        error = _tool_error(sessions_result, "Không thể tìm phiên sạc đang chạy")
        if error:
            return error
        sessions = sessions_result.get("data", [])
        if extraction.charging_session_id is not None:
            sessions = [
                item
                for item in sessions
                if item["id"] == str(extraction.charging_session_id)
            ]
        if len(sessions) != 1:
            return {
                "error_code": "active_session_not_resolved",
                "error_message": (
                    "Không tìm thấy duy nhất một phiên sạc đang hoạt động."
                ),
                "retryable": False,
                "next_action": "handle_error",
            }
        proposed_value = dict(extraction.proposed_value)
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
            "reason": extraction.reason
            or f"Người dùng yêu cầu {extraction.action_type}",
        }
        return {
            "charging_session_id": session_id,
            "pending_action": pending_action,
            "next_action": "create_approval_request",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def create_approval_request_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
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


async def request_approval_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Pause the graph and resume only with a validated approve/reject decision."""

    del config
    resume = ApprovalResume.model_validate(
        interrupt(
            {
                "kind": "approval_required",
                "action": state.get("pending_action"),
                "message": "Hành động này cần bạn phê duyệt trước khi thực hiện.",
            }
        )
    )
    return {
        "approval_decision": resume.decision,
        "approval_response_note": resume.response_note,
        "awaiting_approval": False,
        "next_action": "approve_action" if resume.decision == "approve" else "reject_action",
    }


async def cancel_charging_request_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Cancel the current user's charging request through the domain tool."""

    try:
        user_id, db = _runtime(state, config)
        request_id = state.get("charging_request_id")
        if request_id is None:
            raise ValueError("charging_request_id is required")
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


async def approve_action_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Approve the pending approval request referenced by AgentState."""

    return await _approval_action_node(state, config, approve=True)


async def reject_action_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Reject the pending approval request referenced by AgentState."""

    return await _approval_action_node(state, config, approve=False)


async def _approval_action_node(
    state: AgentState,
    config: RunnableConfig | None,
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


async def general_response_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Answer a general EV-charging question without invoking mutation tools."""

    try:
        response = await _llm(config).ainvoke(
            _messages(
                state,
                """Bạn là trợ lý sạc xe điện. Hãy trả lời ngắn gọn, chính xác câu hỏi
chung của người dùng. Không suy đoán dữ liệu backend và không tuyên bố đã thực hiện
bất kỳ hành động nào nếu không có kết quả tool đáng tin cậy.""",
            )
        )
        return {
            "messages": [AIMessage(content=_content(response))],
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def unknown_response_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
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


async def action_response_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Confirm a successful cancel or approval action using trusted tool data."""

    del config
    result = state.get("tool_result") or {}
    data = result.get("data", {})
    status = data.get("status")
    message = "Thao tác đã được thực hiện thành công."
    if status == "cancelled":
        message = "Yêu cầu sạc đã được hủy thành công."
    elif status == "approved":
        message = "Yêu cầu phê duyệt đã được chấp thuận."
    elif status == "rejected":
        message = "Yêu cầu phê duyệt đã bị từ chối."
    return {"messages": [AIMessage(content=message)], "next_action": "end"}


async def explain_schedule_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Turn trusted schedule data into a concise natural-language explanation."""

    try:
        backend_result = state.get("optimization_result") or state.get("tool_result")
        if not backend_result:
            raise ValueError("Charging schedule data is required")
        response = await _llm(config).ainvoke(
            [
                SystemMessage(content=SCHEDULE_EXPLANATION_SYSTEM_PROMPT),
                HumanMessage(
                    content=json.dumps(backend_result, ensure_ascii=False, default=str)
                ),
            ]
        )
        return {
            "messages": [AIMessage(content=_content(response))],
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def handle_error_node(
    state: AgentState, config: RunnableConfig | None = None
) -> dict[str, Any]:
    """Convert domain/backend errors into a safe, actionable user response."""

    del config
    code = state.get("error_code") or "unknown_error"
    detail = state.get("error_message")
    known_messages = {
        "resource_not_found": "Không tìm thấy dữ liệu phù hợp hoặc bạn không có quyền truy cập.",
        "vehicle_not_found": "Bạn chưa có xe đang hoạt động trong hệ thống.",
        "business_rule_violation": detail or "Yêu cầu chưa đáp ứng điều kiện nghiệp vụ.",
        "invalid_state": detail or "Thao tác không phù hợp với trạng thái hiện tại.",
        "conflict": detail or "Yêu cầu xung đột với dữ liệu hiện tại.",
        "validation_error": "Thông tin cung cấp chưa hợp lệ. Vui lòng kiểm tra lại.",
        "invalid_optimization_input": detail
        or "Optimizer chưa có đủ dữ liệu cấu hình.",
        "infeasible_schedule": detail
        or "Không thể tạo lịch đáp ứng đầy đủ yêu cầu hiện tại.",
        "optimizer_constraint_violation": (
            "Optimizer gặp lỗi ràng buộc nội bộ. Vui lòng thử lại sau."
        ),
        "optimization_error": detail or "Không thể tối ưu lịch sạc lúc này.",
        "internal_error": "Hệ thống đang gặp sự cố tạm thời. Vui lòng thử lại sau.",
        "node_error": "Không thể tiếp tục xử lý yêu cầu lúc này. Vui lòng thử lại.",
    }
    message = known_messages.get(code, detail or "Không thể xử lý yêu cầu.")
    return {
        "messages": [AIMessage(content=message)],
        "next_action": "end",
    }


__all__: Sequence[str] = (
    "action_response_node",
    "approve_action_node",
    "ask_missing_information_node",
    "cancel_charging_request_node",
    "classify_intent_node",
    "create_charging_request_node",
    "create_approval_request_node",
    "explain_schedule_node",
    "extract_charging_request_node",
    "extract_sensitive_action_node",
    "general_response_node",
    "get_charging_schedule_node",
    "handle_error_node",
    "optimize_charging_request_node",
    "reject_action_node",
    "request_approval_node",
    "resolve_vehicle_node",
    "unknown_response_node",
    "validate_required_data_node",
)

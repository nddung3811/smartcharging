"""Typed, bounded planning boundary for the top-level charging agent.

The model may propose an application capability, ask one clarification, or
finish the turn.  It never names graph nodes or service methods directly.
Every proposed capability is checked by :class:`AgentToolPolicy` before the
existing deterministic workflows are entered.
"""

import hashlib
import json
import logging
import unicodedata
from typing import Any, Optional

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from pydantic import ValidationError

from src.agents.dialogue import clarification_update
from src.agents.nodes._shared import _latest_user_content, _structured
from src.agents.policy import (
    AgentDecision,
    AgentToolArguments,
    AgentToolPolicy,
)
from src.agents.state import AgentState, reset_workflow_state
from src.agents.text_heuristics import (
    _explicit_charging_preference,
    _explicit_soc_values,
    _relative_departure_time,
)
from src.core.timezone import local_now

logger = logging.getLogger(__name__)

MAX_TOOL_RESULT_ITEMS = 10
MAX_TOOL_RESULT_DEPTH = 4
MAX_TOOL_RESULT_TEXT = 500

CAPABILITY_HELP_MESSAGE = (
    "Mình có thể xem danh sách xe và mức pin hiện có trong tài khoản; tìm trạm, "
    "xem cổng trống và chỉ đường; tạo, cập nhật, tối ưu hoặc hủy yêu cầu sạc; "
    "xem lịch hiện tại/lịch sử sạc; và hỗ trợ các thao tác với phiên sạc đang chạy. "
    "Bạn chỉ cần nói thẳng việc muốn làm, không cần xác nhận lại câu hỏi này."
)


AGENT_PLANNER_SYSTEM_PROMPT = """Bạn là bộ lập kế hoạch có giới hạn cho Smart City EV Charging Agent.

Bạn không phân loại intent và không tự quyết định business logic. Ở mỗi bước chỉ
được chọn đúng một trong ba decision theo schema:

- tool_call: gọi đúng một capability để đọc hoặc thay đổi dữ liệu;
- clarification: hỏi một câu ngắn khi chưa biết capability/ngữ nghĩa người dùng;
- final_answer: kết thúc bằng câu trả lời dựa trên kết quả tool đáng tin cậy.

Capabilities:
- list_user_vehicles: xem xe thuộc tài khoản;
- create_charging_request: bắt đầu yêu cầu sạc mới;
- update_charging_request: sửa target/deadline của yêu cầu hiện có;
- optimize_charging_request: tối ưu lại yêu cầu hiện có;
- view_charging_schedule: xem lịch hiện tại hoặc lịch sử;
- find_nearby_stations: tìm trạm gần vị trí đáng tin cậy của frontend;
- get_station_realtime: trạng thái của một trạm cụ thể;
- get_directions: đường tới một trạm cụ thể;
- station_assistance: tìm trạm tương thích và kiểm tra xe có đủ pin tới nơi;
- cancel_charging_request: hủy yêu cầu hiện có;
- request_sensitive_action: giảm công suất, tạm dừng, dừng hoặc reschedule phiên đang chạy.

Quy tắc an toàn:
1. Không tuyên bố dữ liệu backend, feasibility, ownership, giá, lịch hay action đã
   hoàn tất nếu chưa có kết quả tool trong trusted state.
2. Không tạo UUID, vị trí, SoC, deadline hoặc giá trị còn thiếu. Chỉ đưa vào
   arguments dữ liệu người dùng nói rõ trong lượt mới nhất hoặc ID trusted state.
   Riêng selected_station_id chỉ là trạm đang xem trên UI: không đưa nó vào yêu
   cầu sạc nếu người dùng không nói rõ “trạm này” hoặc gọi tên/mã trạm.
3. Một câu có nhiều mục tiêu được xử lý tuần tự bằng nhiều tool_call, không tạo
   nhãn phân loại tổng hợp. Sau mỗi tool, đọc trusted state rồi chọn bước kế tiếp.
4. Action nhạy cảm chỉ gọi request_sensitive_action; policy/service sẽ quyết định
   approval_required. Bạn không được tự bỏ qua phê duyệt.
5. Nếu tool vừa tạo một câu hỏi làm rõ (next_action=wait_for_user), hãy final_answer
   bằng đúng ý câu hỏi đó và không gọi thêm tool.
6. Không gọi lại cùng capability với cùng arguments trong một lượt.
7. Trả lời người dùng bằng tiếng Việt tự nhiên; không nhắc tên field nội bộ.

Quy tắc chọn decision:
- Khi đã xác định được capability, luôn trả tool_call, kể cả khi arguments còn
  thiếu. Workflow của capability chịu trách nhiệm hỏi SoC, deadline, vị trí,
  lựa chọn xe/trạm/yêu cầu và xác thực dữ liệu. Không dùng clarification để tự
  hỏi các dữ liệu nghiệp vụ đó.
- Chỉ dùng clarification khi chính tác vụ người dùng muốn làm còn mơ hồ đến mức
  chưa thể chọn capability.
- Nếu trusted state có active_capability và next_action=wait_for_user, một câu
  trả lời ngắn phải tiếp tục capability đó. Đưa các giá trị nói rõ vào arguments.
- Nếu last_tool_ok=true và capability hiện tại đã trả đủ dữ liệu cho yêu cầu,
  dùng final_answer dựa trên dữ liệu đó. Không gọi lại capability vừa thành công.
- Lời chào, câu xã giao hoặc tiếng lóng không yêu cầu dữ liệu backend thì dùng
  final_answer. Đại từ/cách xưng hô như "đại ca", "bạn", "mình" không phải tên
  xe hoặc tên trạm.

Ví dụ:
- "sạc xe ..." -> tool_call create_charging_request với
  arguments rỗng nếu chưa có thêm dữ liệu; không tự hỏi SoC ở planner.
- Đang chờ current_soc và target_soc, người dùng trả "10-100" -> tool_call
  create_charging_request với current_soc=10, target_soc=100.
- "tìm trạm sạc gần nhất", "tìm trạm sạc gần đây nhất" -> tool_call
  find_nearby_stations với limit=1; "tìm 2 trạm gần nhất" -> limit=2.
- "trạm gần thứ 2" -> find_nearby_stations với result_selection.ordinal=2.
- "trạm xa nhất trong 3km" -> find_nearby_stations với radius_km=3,
  limit=1 và result_selection.sort_by="distance", sort_order="desc".
- Khi người dùng nêu tên hoặc mã trạm như "OCP3", dùng get_station_realtime;
  không truyền station_query vào find_nearby_stations.
- "chào bạn", "ê cu" -> final_answer thân thiện, không gọi tool.

Ràng buộc output:
- tool_call: phải có tool_name, message phải null;
- clarification/final_answer: phải có message, tool_name phải null;
- arguments chỉ chứa field có trong schema, không điền field không liên quan.
"""


def _turn_key(state: AgentState) -> str:
    humans = [message for message in state.get("messages", []) if isinstance(message, HumanMessage)]
    latest = humans[-1] if humans else None
    identity = getattr(latest, "id", None) if latest is not None else None
    material = f"{len(humans)}:{identity or _latest_user_content(state)}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _normalized_user_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.casefold())
    return " ".join(
        "".join(character for character in decomposed if not unicodedata.combining(character))
        .replace("đ", "d")
        .split()
    )


def _direct_conversation_decision(state: AgentState) -> AgentDecision | None:
    """Handle safe conversational questions that do not need model routing."""

    latest = _normalized_user_text(_latest_user_content(state))
    if any(
        marker in latest
        for marker in (
            "co the lam gi",
            "lam duoc gi",
            "ho tro gi",
            "co chuc nang gi",
            "nhung chuc nang",
        )
    ):
        return AgentDecision(kind="final_answer", message=CAPABILITY_HELP_MESSAGE)

    if "vi tri hien tai" in latest and ("o dau" in latest or "la gi" in latest):
        location = state.get("current_location") or {}
        latitude = location.get("latitude")
        longitude = location.get("longitude")
        if latitude is None or longitude is None:
            message = (
                "Mình chưa nhận được vị trí hiện tại từ trình duyệt. "
                "Bạn hãy cấp quyền vị trí hoặc nhập địa chỉ/khu vực hiện tại."
            )
        elif location.get("display_name"):
            message = f"Vị trí hiện tại trình duyệt cung cấp là {location['display_name']}."
        else:
            message = (
                "Trình duyệt đang cung cấp vị trí gần tọa độ "
                f"{float(latitude):.6f}, {float(longitude):.6f}."
            )
        return AgentDecision(kind="final_answer", message=message)

    battery_markers = ("pin hien tai", "trang thai pin", "muc pin")
    if any(marker in latest for marker in battery_markers):
        if "biet" in latest and any(marker in latest for marker in ("sao", "tai sao", "nguon")):
            return AgentDecision(
                kind="final_answer",
                message=(
                    "Mình chỉ đọc mức pin hiện tại đã được lưu cho xe trong tài khoản của bạn; "
                    "nếu hệ thống chưa nhận được dữ liệu SoC thì mình sẽ nói rõ là chưa có dữ liệu, "
                    "không suy ra từ dung lượng pin kWh."
                ),
            )
        return AgentDecision(kind="tool_call", tool_name="list_user_vehicles")
    return None


def _bounded_tool_value(value: Any, *, depth: int = 0) -> Any:
    """Bound trusted observations before they enter the model context."""

    if depth >= MAX_TOOL_RESULT_DEPTH:
        return "[truncated]"
    if isinstance(value, dict):
        return {
            str(key): _bounded_tool_value(item, depth=depth + 1)
            for key, item in list(value.items())[:MAX_TOOL_RESULT_ITEMS]
        }
    if isinstance(value, (list, tuple)):
        items = [_bounded_tool_value(item, depth=depth + 1) for item in value[:MAX_TOOL_RESULT_ITEMS]]
        if len(value) > MAX_TOOL_RESULT_ITEMS:
            items.append(f"[{len(value) - MAX_TOOL_RESULT_ITEMS} more items]")
        return items
    if isinstance(value, str) and len(value) > MAX_TOOL_RESULT_TEXT:
        return value[:MAX_TOOL_RESULT_TEXT] + "…"
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def trusted_planner_context(state: AgentState) -> dict[str, Any]:
    """Expose a compact, JSON-safe view; never expose runtime handles."""

    last_message = ""
    messages = state.get("messages", [])
    if messages and isinstance(messages[-1], AIMessage):
        last_message = str(messages[-1].content)
    result = state.get("tool_result") or {}
    return {
        "active_capability": state.get("active_capability"),
        "selected_vehicle_id": str(state["selected_vehicle_id"]) if state.get("selected_vehicle_id") else None,
        "selected_station_id": str(state["selected_station_id"]) if state.get("selected_station_id") else None,
        "charging_request_id": str(state["charging_request_id"]) if state.get("charging_request_id") else None,
        "charging_schedule_id": str(state["charging_schedule_id"]) if state.get("charging_schedule_id") else None,
        "has_trusted_location": bool((state.get("current_location") or {}).get("latitude") is not None),
        "missing_fields": list(state.get("missing_fields", [])),
        "dialogue_frame": _bounded_tool_value(state.get("dialogue_frame") or {}),
        "sensitive_action_draft": _bounded_tool_value(state.get("sensitive_action_draft") or {}),
        "next_action": state.get("next_action"),
        "last_tool_ok": result.get("ok") if isinstance(result, dict) else None,
        "last_tool_data": (_bounded_tool_value(result.get("data")) if isinstance(result, dict) else None),
        "verified_offers": _bounded_tool_value(state.get("verified_offers") or []),
        "last_capability_message": _bounded_tool_value(last_message),
        "executed_calls": len(state.get("agent_tool_history", [])),
    }


def _recover_pending_charging_decision(state: AgentState) -> AgentDecision | None:
    """Resume a known charging workflow from high-confidence scalar answers."""

    if not (
        state.get("active_capability") == "create_charging_request" and state.get("next_action") == "wait_for_user"
    ):
        return None
    latest = _latest_user_content(state)
    missing = state.get("missing_fields", [])
    arguments: dict[str, Any] = dict(_explicit_soc_values(latest, missing))
    departure = _relative_departure_time(latest, local_now())
    if departure is not None:
        arguments["departure_time"] = departure
        arguments["charge_immediately"] = False
    preference = _explicit_charging_preference(latest, missing)
    if preference is not None:
        arguments["charge_immediately"] = preference
    if not arguments:
        return None
    return AgentDecision(
        kind="tool_call",
        tool_name="create_charging_request",
        arguments=AgentToolArguments.model_validate(arguments),
    )


def _finalize_repeated_success(
    state: AgentState,
    decision: AgentDecision,
    *,
    is_new_turn: bool,
) -> AgentDecision:
    """Use the existing trusted response instead of re-running one capability."""

    result = state.get("tool_result") or {}
    if not (
        not is_new_turn
        and decision.kind == "tool_call"
        and decision.tool_name == state.get("active_capability")
        and state.get("agent_tool_history")
        and isinstance(result, dict)
        and result.get("ok") is True
    ):
        return decision
    messages = state.get("messages", [])
    last_message = messages[-1] if messages else None
    if not isinstance(last_message, AIMessage) or not str(last_message.content).strip():
        return decision
    return AgentDecision(kind="final_answer", message=str(last_message.content))


def _normalize_station_decision(decision: AgentDecision) -> AgentDecision:
    """Repair a named-station lookup before deterministic policy validation."""

    if decision.kind != "tool_call" or decision.tool_name != "find_nearby_stations":
        return decision
    arguments = decision.arguments.model_dump(mode="python", exclude_none=True)
    if not arguments.get("station_id") and not arguments.get("station_query"):
        return decision
    station_arguments = {
        key: arguments[key] for key in ("station_id", "station_query") if arguments.get(key) is not None
    }
    return AgentDecision(
        kind="tool_call",
        tool_name="get_station_realtime",
        arguments=AgentToolArguments.model_validate(station_arguments),
    )


async def agent_planner_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Ask the LLM for one typed next action; execution happens elsewhere."""

    turn_key = _turn_key(state)
    is_new_turn = state.get("agent_turn_key") != turn_key
    working_state = dict(state)
    if is_new_turn:
        working_state["agent_tool_steps"] = 0
        working_state["agent_tool_history"] = []
        working_state["tool_result"] = None
    prompt = (
        AGENT_PLANNER_SYSTEM_PROMPT
        + "\n\nTrusted state do hệ thống cung cấp:\n"
        + json.dumps(trusted_planner_context(working_state), ensure_ascii=False, default=str)
    )
    decision = _direct_conversation_decision(working_state) if is_new_turn else None
    if decision is None:
        for attempt in range(2):
            try:
                decision = await _structured(working_state, config, prompt, AgentDecision)
                break
            except Exception as exc:
                details = None
                if isinstance(exc, ValidationError):
                    details = [
                        {"location": list(error["loc"]), "type": error["type"]}
                        for error in exc.errors(include_input=False)
                    ]
                logger.warning(
                    "Agent planner structured output failed (attempt %s/2, %s, details=%s)",
                    attempt + 1,
                    type(exc).__name__,
                    details,
                )
                prompt += (
                    "\n\nOutput trước không hợp lệ. Hãy thử lại đúng schema và các "
                    "ràng buộc output; không thêm field ngoài schema."
                )
    if decision is None:
        decision = _recover_pending_charging_decision(working_state)
    if decision is None:
        decision = AgentDecision(
            kind="final_answer",
            message=(
                "Mình chưa thể lập kế hoạch an toàn cho yêu cầu này. " "Bạn hãy diễn đạt lại tác vụ muốn thực hiện."
            ),
        )
    decision = _normalize_station_decision(decision)
    decision = _finalize_repeated_success(
        working_state,
        decision,
        is_new_turn=is_new_turn,
    )
    return {
        "agent_decision": decision.model_dump(mode="json", exclude_none=True),
        "agent_turn_key": turn_key,
        "agent_is_new_turn": is_new_turn,
        "agent_tool_steps": int(working_state.get("agent_tool_steps", 0)),
        "agent_tool_history": list(working_state.get("agent_tool_history", [])),
        "error_code": None,
        "error_message": None,
        "retryable": False,
        **({"tool_result": None} if is_new_turn else {}),
    }


def agent_policy_node(state: AgentState) -> dict[str, Any]:
    """Validate and record a proposed call before any capability executes."""

    try:
        decision = AgentDecision.model_validate(state.get("agent_decision"))
    except Exception:
        return {
            "agent_policy_error": {
                "code": "invalid_tool_proposal",
                "message": "Kế hoạch của agent không đúng schema an toàn.",
            }
        }
    policy_decision = AgentToolPolicy().evaluate(state, decision)
    if not policy_decision.allowed:
        return {
            "agent_policy_error": {
                "code": policy_decision.error_code or "invalid_tool_proposal",
                "message": policy_decision.reason or "Tool call bị từ chối.",
                "tool_name": str(decision.tool_name or ""),
                **(
                    {"arguments": list(policy_decision.rejected_arguments)}
                    if policy_decision.rejected_arguments
                    else {}
                ),
            }
        }
    history = [*state.get("agent_tool_history", []), str(policy_decision.fingerprint)]
    arguments = decision.arguments.model_dump(mode="python", exclude_none=True)
    resuming_waiting_workflow = bool(
        state.get("agent_is_new_turn")
        and state.get("next_action") == "wait_for_user"
        and state.get("active_capability") == decision.tool_name
    )
    if resuming_waiting_workflow:
        arguments = {
            **dict(state.get("planned_tool_arguments") or {}),
            **arguments,
        }
    starting_fresh_workflow = bool(state.get("agent_is_new_turn") and not resuming_waiting_workflow)
    reset: dict[str, Any] = {}
    if starting_fresh_workflow:
        preserve_request = decision.tool_name in {
            "update_charging_request",
            "optimize_charging_request",
            "view_charging_schedule",
            "cancel_charging_request",
        }
        reset = reset_workflow_state(
            state,
            preserve_request_id=preserve_request,
        )
    extracted = dict(reset.get("extracted_data", state.get("extracted_data", {})))
    if decision.tool_name != "create_charging_request":
        for key in (
            "current_soc",
            "target_soc",
            "departure_time",
            "charge_immediately",
        ):
            if key in arguments:
                extracted[key] = arguments[key]
    update: dict[str, Any] = {
        **reset,
        "active_capability": decision.tool_name,
        "agent_is_new_turn": False,
        "agent_tool_steps": int(state.get("agent_tool_steps", 0)) + 1,
        "agent_tool_history": history,
        "agent_policy_error": None,
        "planned_tool_arguments": arguments,
        "extracted_data": extracted,
        "workflow_outcome": None,
    }
    for key in ("charging_request_id", "charging_schedule_id", "charging_session_id", "station_id"):
        if arguments.get(key) is not None:
            state_key = "selected_station_id" if key == "station_id" else key
            update[state_key] = arguments[key]
    return update


def planner_route(state: AgentState) -> str:
    try:
        decision = AgentDecision.model_validate(state.get("agent_decision"))
    except Exception:
        return "policy_error"
    return "policy" if decision.kind == "tool_call" else "finalize"


def policy_route(state: AgentState) -> str:
    if state.get("agent_policy_error"):
        return "policy_error"
    decision = AgentDecision.model_validate(state.get("agent_decision"))
    return str(decision.tool_name)


def agent_finalize_node(state: AgentState) -> dict[str, Any]:
    decision = AgentDecision.model_validate(state.get("agent_decision"))
    messages = state.get("messages", [])
    if decision.kind == "clarification":
        clarification = clarification_update(state, ["capability"], str(decision.message))
        return {
            "messages": [AIMessage(content=clarification.pop("message"))],
            "missing_fields": ["capability"],
            "active_capability": None,
            "next_action": "wait_for_user",
            **clarification,
        }
    if messages and isinstance(messages[-1], AIMessage) and str(messages[-1].content) == str(decision.message):
        return {"next_action": "end"}
    return {"messages": [AIMessage(content=str(decision.message))], "next_action": "end"}


def agent_policy_error_node(state: AgentState) -> dict[str, Any]:
    raw_error = state.get("agent_policy_error") or {}
    if isinstance(raw_error, str):
        code = "tool_budget_exhausted" if raw_error == "tool-call budget exhausted" else "invalid_tool_proposal"
        reason = raw_error
        details: dict[str, Any] = {}
    else:
        details = dict(raw_error)
        code = str(details.get("code") or "invalid_tool_proposal")
        reason = str(details.get("message") or "Tool call không vượt qua policy.")
    if code == "tool_budget_exhausted":
        completed_messages: list[str] = []
        for item in reversed(state.get("messages", [])):
            if isinstance(item, HumanMessage):
                break
            if isinstance(item, AIMessage) and str(item.content).strip():
                completed_messages.append(str(item.content).strip())
        completed_messages.reverse()
        # Keep the graceful fallback bounded even if each capability produced a
        # verbose observation. The original trusted messages remain in state.
        summary = "\n\n".join(completed_messages[-3:])
        decision = state.get("agent_decision") or {}
        pending_tool = str(decision.get("tool_name") or "bước còn lại")
        continuation = (
            "Mình đã dùng hết giới hạn thao tác an toàn của lượt này. "
            f"Phần `{pending_tool}` chưa được thực hiện; bạn hãy gửi một tin nhắn mới để mình tiếp tục."
        )
        message = f"{summary}\n\n{continuation}" if summary else continuation
        return {
            "messages": [AIMessage(content=message)],
            "error_code": "agent_tool_budget_exhausted",
            "error_message": str(reason),
            "retryable": True,
            "next_action": "end",
        }
    messages = {
        "unsupported_arguments": (
            "Mình đã chọn một thao tác nhưng tham số không phù hợp với khả năng đó. "
            "Mình chưa thực hiện thao tác; bạn hãy nêu lại tên trạm hoặc yêu cầu tìm quanh vị trí."
        ),
        "duplicate_tool_call": "Thao tác này đã được thực hiện trong lượt hiện tại nên mình không gọi lại.",
        "missing_required_argument": "Mình còn thiếu thông tin bắt buộc để thực hiện thao tác này an toàn.",
        "system_tool_call_forbidden": "Sự kiện hệ thống này không được phép gọi công cụ hội thoại.",
        "invalid_tool_proposal": "Kế hoạch thao tác không hợp lệ nên mình chưa thực hiện thay đổi nào.",
    }
    return {
        "messages": [AIMessage(content=messages.get(code, messages["invalid_tool_proposal"]))],
        "error_code": f"agent_policy_{code}",
        "error_message": str(reason),
        "retryable": False,
        "next_action": "end",
    }


__all__ = [
    "agent_finalize_node",
    "agent_planner_node",
    "agent_policy_error_node",
    "agent_policy_node",
    "planner_route",
    "policy_route",
    "trusted_planner_context",
]

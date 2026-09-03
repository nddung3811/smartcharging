"""Responses agent nodes."""

import re
from typing import Any, Optional

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from src.agents.dialogue import clarification_update
from src.agents.state import AgentState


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


async def handle_error_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Convert domain/backend errors into a safe, actionable user response."""

    del config
    code = state.get("error_code") or "unknown_error"
    detail = state.get("error_message")
    structured_messages = {
        "compatible_chargers_required": (
            "Hiện chưa tìm thấy trụ sạc phù hợp với vị trí, bán kính và yêu cầu "
            "của bạn. Bạn có thể mở rộng bán kính tìm kiếm hoặc bỏ trạm ưu tiên."
        ),
        "station_charger_required": "Mỗi trạm phải có ít nhất một trụ sạc.",
        "departure_time_not_future": ("Thời điểm cần xe phải nằm trong tương lai. Bạn muốn lấy xe vào lúc nào?"),
        "charging_window_invalid": (
            "Thời điểm cần xe phải sau thời điểm bắt đầu sớm nhất. " "Bạn muốn lấy xe vào lúc nào?"
        ),
        "charging_request_not_found": "Không tìm thấy yêu cầu sạc phù hợp của bạn.",
        "charging_request_not_editable": "Yêu cầu sạc này đã kết thúc nên không thể chỉnh sửa thêm.",
        "charging_request_not_cancellable": "Yêu cầu sạc này đã kết thúc nên không thể hủy thêm.",
        "target_soc_not_above_current": "Mức pin mục tiêu phải cao hơn mức pin hiện tại.",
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
            "Bộ tối ưu chưa kịp xác minh phương án sạc an toàn. " "Vui lòng thử lại sau ít phút."
        ),
        "proven_infeasible": (
            "Không có lịch sạc nào đáp ứng được đầy đủ yêu cầu của bạn. "
            "Bạn thử lùi giờ lấy xe, hạ mức pin mục tiêu hoặc chọn trạm khác nhé."
        ),
        "stale_decision": (
            "Phương án này không còn hiệu lực vì tình trạng các trạm đã thay đổi. "
            "Bạn nhắn cho mình để tìm phương án mới nhé."
        ),
        "revalidation_required": (
            "Phương án cũ không còn phù hợp khi kiểm tra lại nên chưa đặt được lịch. "
            "Bạn chọn giúp mình một phương án sạc khác nhé."
        ),
        "optimizer_constraint_violation": (
            "Hệ thống chưa xếp được lịch sạc lúc này. Bạn thử lại sau ít phút nhé."
        ),
        "optimization_error": "Không thể tối ưu lịch sạc lúc này.",
        "internal_error": "Hệ thống đang gặp sự cố tạm thời. Vui lòng thử lại sau.",
        "node_error": "Không thể tiếp tục xử lý yêu cầu lúc này. Vui lòng thử lại.",
        "selection_required": detail or "Hãy chọn xe hoặc yêu cầu sạc cần xử lý.",
    }
    message = structured_messages.get(code) or known_messages.get(
        code, "Không thể xử lý yêu cầu lúc này. Vui lòng thử lại."
    )
    if (
        detail
        and re.search(r"[À-ỹĐđ]", detail)
        and code
        not in {
            "internal_error",
            "node_error",
        }
    ):
        message = detail
    if code == "selection_required":
        missing = list(state.get("missing_fields") or ["capability"])
        clarification = clarification_update(state, missing, message)
        return {
            "messages": [AIMessage(content=clarification.pop("message"))],
            "missing_fields": missing,
            "next_action": "wait_for_user",
            **clarification,
        }
    return {"messages": [AIMessage(content=message)], "next_action": "end"}


__all__ = [
    "action_response_node",
    "handle_error_node",
]

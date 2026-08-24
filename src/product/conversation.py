from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

VIETNAM_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")
LiveConversationCompletion = Callable[[dict[str, Any]], dict[str, Any]]

REQUEST_STATUS_TEXT = {
    "CLARIFICATION_REQUIRED": "chờ tài xế bổ sung thông tin",
    "OPTIMIZING": "đang tính toán",
    "VERIFIED_OPTIONS_READY": "đã có phương án xác minh",
    "NO_FEASIBLE": "chưa tìm được phương án khả thi",
    "SAFE_FAILURE": "tạm dừng an toàn",
    "REVIEW_REQUIRED": "cần người vận hành xem lại",
}
EVENT_TEXT = {
    "REQUEST_SUBMITTED": "đã tiếp nhận yêu cầu",
    "LOCATION_UPDATED": "đã cập nhật vị trí và nhu cầu",
    "OPTIMIZATION_QUEUED": "đã đưa vào hàng chờ tối ưu",
    "OPTIMIZATION_COMPLETED": "đã hoàn tất tính toán",
    "CONVERSATION_TURN_RECORDED": "đã lưu lượt hội thoại tài xế",
    "OPERATOR_ASSISTANT_TURN_RECORDED": "đã lưu lượt trao đổi vận hành",
    "RESERVATION_CREATED": "tài xế đã giữ chỗ",
    "RESERVATION_CHECKED_IN": "tài xế đã đến trạm",
    "RESERVATION_NO_SHOW": "đã giải phóng chỗ do quá hạn",
    "RESERVATION_CANCELLED": "tài xế đã hủy giữ chỗ",
    "CHARGING_SESSION_CREATED": "đã tạo phiên sạc",
    "CHARGING_CHARGING": "phiên sạc đang hoạt động",
    "CHARGING_COMPLETED": "phiên sạc đã hoàn tất",
}
SOURCE_TEXT = {
    "DRIVER": "tài xế",
    "PRODUCT": "hệ thống",
    "OPTIMIZER": "bộ tối ưu",
    "OPERATOR": "người vận hành",
    "SCHEDULER": "lịch tự động",
    "AGENT": "trợ lý",
}


def _fold(value: str) -> str:
    return unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().casefold()


def _last_match(pattern: str, text: str, *, flags: int = re.IGNORECASE) -> str | None:
    matches = re.findall(pattern, text, flags=flags)
    if not matches:
        return None
    value = matches[-1]
    return " ".join(value).strip() if isinstance(value, tuple) else str(value).strip()


def _deadline_at(text: str, display_value: str | None) -> str | None:
    if not display_value:
        return None
    time_match = re.search(r"(\d{1,2})[:h](\d{2})", display_value)
    if not time_match:
        return None
    now = datetime.now(VIETNAM_TIMEZONE)
    folded = _fold(text)
    day = now.date()
    explicit_date = re.search(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?", display_value)
    if explicit_date:
        year = int(explicit_date.group(3) or now.year)
        if year < 100:
            year += 2000
        try:
            day = day.replace(year=year, month=int(explicit_date.group(2)), day=int(explicit_date.group(1)))
        except ValueError:
            return None
    elif "ngay mai" in folded:
        day += timedelta(days=1)
    candidate = datetime.combine(
        day,
        datetime.min.time().replace(hour=int(time_match.group(1)), minute=int(time_match.group(2))),
        tzinfo=VIETNAM_TIMEZONE,
    )
    if not explicit_date and "hom nay" not in folded and "ngay mai" not in folded and candidate <= now:
        candidate += timedelta(days=1)
    return candidate.isoformat()


def _minute_clock(value: Any) -> str | None:
    try:
        minute = round(float(value)) % 1440
    except (TypeError, ValueError):
        return None
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _display_datetime(value: Any) -> str | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(VIETNAM_TIMEZONE)
    except (TypeError, ValueError):
        return None
    return parsed.strftime("%H:%M ngày %d/%m/%Y")


def _runtime_reply(projection: dict[str, Any], utterance: str) -> str | None:
    folded = _fold(utterance)
    if not any(marker in folded for marker in ("trang thai", "dang sac", "giu cho", "check-in", "check in", "khi nao", "tiep theo", "con bao lau", "eta")):
        return None
    charging = projection.get("charging_session") or {}
    reservation = projection.get("reservation") or {}
    if charging:
        status_copy = {
            "WAITING_FOR_CONNECTION": "đang chờ kết nối xe với bộ sạc",
            "CONNECTED": "đã kết nối và đang chờ bắt đầu sạc",
            "CHARGING": "đang sạc",
            "PAUSED": "đang tạm dừng",
            "COMPLETED": "đã sạc xong",
            "FAULTED": "đang cần người vận hành hỗ trợ",
            "CANCELLED": "đã hủy",
        }.get(charging.get("status"), "đang được cập nhật")
        parts = [f"Phiên sạc hiện {status_copy}"]
        eta = _display_datetime(charging.get("estimated_completion_at"))
        if eta:
            parts.append(f"dự kiến hoàn tất lúc {eta}")
        remaining = charging.get("remaining_energy_kwh")
        if isinstance(remaining, int | float):
            parts.append(f"còn {remaining:g} kWh")
        if charging.get("eta_reason_code") in {"ESTIMATE_DELAYED", "ESTIMATE_IMPROVED"}:
            parts.append("thời gian vừa được tính lại từ công suất quan sát mới nhất")
        return ". ".join(parts) + "."
    if reservation:
        status = reservation.get("status")
        if status == "RESERVED":
            hold = _display_datetime(reservation.get("hold_until"))
            return f"Chỗ sạc đang được giữ tại {reservation.get('station_id')}. Bạn cần đến và check-in trước {hold or 'thời hạn hiển thị'}; quá hạn hệ thống sẽ tự giải phóng chỗ."
        if status == "CHECKED_IN":
            return f"Bạn đã check-in tại {reservation.get('station_id')}. Bước tiếp theo là kết nối xe và bắt đầu phiên sạc."
        if status == "NO_SHOW":
            return "Chỗ sạc đã được giải phóng vì quá hạn check-in. Yêu cầu vẫn được lưu và hệ thống có thể đánh giá lại phương án mới."
        if status == "CANCELLED":
            return "Giữ chỗ đã được hủy; lịch sử yêu cầu vẫn được lưu."
    return None


def conversation_facts(turns: list[dict[str, str]]) -> dict[str, Any]:
    driver_text = "\n".join(turn["content"] for turn in turns if turn.get("role") == "driver")
    folded = _fold(driver_text)
    percentages = re.findall(r"(\d+(?:[.,]\d+)?)\s*%", driver_text)
    model = _last_match(r"\b(VF\s*\d+(?:\s*Plus)?)\b", driver_text)
    energy = _last_match(r"(\d+(?:[.,]\d+)?)\s*kWh\b", driver_text)
    deadline = _last_match(
        r"(?:trước|xong trước|hạn)\s*(?:(\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)\s*)?(\d{1,2}[:h]\d{2})",
        driver_text,
    )
    location = _last_match(
        r"(?:vị trí(?: của tôi)?(?: đang đứng)?|địa chỉ(?: của tôi)?|tôi đang(?: đứng)?)\s*(?:là|ở)\s*([^.!?\n]+)",
        driver_text,
    )
    connector = "CHADEMO" if "chademo" in folded else "CCS2" if "ccs2" in folded else None
    return {
        "vehicle_model": model,
        "current_soc_percent": percentages[-2] if len(percentages) >= 2 else None,
        "target_soc_percent": percentages[-1] if len(percentages) >= 2 else None,
        "required_energy_kwh": energy,
        "deadline": deadline,
        "deadline_at": _deadline_at(driver_text, deadline),
        "location_text": location,
        "connector_type": connector,
    }


def build_conversation_response(
    request: dict[str, Any],
    turns: list[dict[str, str]],
) -> dict[str, Any]:
    facts = conversation_facts(turns)
    projection = request.get("projection") or {}
    offers = list(projection.get("offers") or [])
    latest = turns[-1]["content"] if turns else ""
    folded_latest = _fold(latest)
    runtime_reply = _runtime_reply(projection, latest)
    if runtime_reply:
        return {
            "reply": runtime_reply,
            "missing_fields": [],
            "facts": facts,
            "mode": "GROUNDED_RUNTIME_CONTEXT",
        }
    if offers and any(marker in folded_latest for marker in ("phuong an", "trang thai", "tai sao", "vi sao")):
        first = offers[0]
        station_name = (first.get("station") or {}).get("name") or first.get("station_id")
        return {
            "reply": (
                f"Yêu cầu hiện có {len(offers)} phương án đã xác minh. "
                f"Phương án đang đứng đầu là {station_name}. "
                "Bạn có thể mở chi tiết để xem thời gian, chi phí và bằng chứng của từng trạm."
            ),
            "missing_fields": [],
            "facts": facts,
            "mode": "DETERMINISTIC_CONTEXT",
        }

    has_energy_need = bool(
        facts["required_energy_kwh"]
        or (facts["vehicle_model"] and facts["current_soc_percent"] and facts["target_soc_percent"])
    )
    missing: list[str] = []
    if not has_energy_need:
        missing.append("vehicle_or_energy")
    if not facts["deadline"]:
        missing.append("deadline")
    if not facts["location_text"]:
        missing.append("location")

    remembered: list[str] = []
    if facts["vehicle_model"]:
        remembered.append(f"xe {facts['vehicle_model']}")
    if facts["current_soc_percent"] and facts["target_soc_percent"]:
        remembered.append(
            f"pin từ {facts['current_soc_percent']}% lên {facts['target_soc_percent']}%"
        )
    if facts["required_energy_kwh"]:
        remembered.append(f"nhu cầu {facts['required_energy_kwh']} kWh")
    if facts["deadline"]:
        remembered.append(f"hạn {facts['deadline']}")
    if facts["location_text"]:
        remembered.append(f"vị trí {facts['location_text']}")

    prefix = f"Mình đã nhớ {', '.join(remembered)}. " if remembered else ""
    if missing:
        prompts = {
            "vehicle_or_energy": "xe, mức pin hiện tại và mức pin mong muốn (hoặc số kWh cần sạc)",
            "deadline": "ngày và giờ cần sạc xong",
            "location": "vị trí hiện tại hoặc khu vực muốn tìm trạm",
        }
        needed = [prompts[item] for item in missing]
        reply = prefix + "Để tìm phương án đúng, bạn bổ sung " + "; ".join(needed) + "."
    else:
        reply = (
            prefix
            + "Thông tin hội thoại đã đủ để tạo yêu cầu theo vị trí. "
            "Chọn “Dùng thông tin này” ở phần xe và vị trí để hệ thống tính nhu cầu, đường đi và kiểm tra phương án trên dữ liệu vận hành."
        )
    return {
        "reply": reply,
        "missing_fields": missing,
        "facts": facts,
        "mode": "DETERMINISTIC_CONTEXT",
    }


def build_operator_response(
    request: dict[str, Any],
    events: list[dict[str, Any]],
    utterance: str,
) -> dict[str, Any]:
    projection = request.get("projection") or {}
    canonical = projection.get("canonical_request") or {}
    offers = list(projection.get("offers") or [])
    folded = _fold(utterance)
    evidence_refs = [f"request:{request['request_id']}:v{request['version']}"]
    runtime_reply = _runtime_reply(projection, utterance)
    if runtime_reply:
        if projection.get("reservation"):
            evidence_refs.append(f"reservation:{projection['reservation'].get('reservation_id')}")
        if projection.get("charging_session"):
            evidence_refs.append(f"charging-session:{projection['charging_session'].get('charging_session_id')}")
        return {"reply": runtime_reply, "evidence_refs": evidence_refs, "mode": "GROUNDED_READ_ONLY"}
    ordinal = 0
    if re.search(r"(?:thu|so)\s*(?:2|hai)\b", folded):
        ordinal = 1
    elif re.search(r"(?:thu|so)\s*(?:3|ba)\b", folded):
        ordinal = 2
    if any(marker in folded for marker in ("phuong an", "tram", "lua chon", "tai sao", "vi sao")):
        if ordinal >= len(offers):
            reply = f"Yêu cầu hiện chỉ có {len(offers)} phương án đã xác minh; chưa có phương án thứ {ordinal + 1} để đối chiếu."
        else:
            offer = offers[ordinal]
            station_name = (offer.get("station") or {}).get("name") or offer.get("station_id")
            travel = offer.get("travel_time_min", offer.get("travel_minutes"))
            completion = _minute_clock(offer.get("completion_minute"))
            evidence_refs.append(f"station:{offer.get('station_id')}")
            details = [f"di chuyển khoảng {round(float(travel))} phút"] if travel is not None else []
            if completion is not None:
                details.append(f"dự kiến hoàn tất lúc {completion}")
            reply = f"Phương án {ordinal + 1} là {station_name}"
            reply += f", {', '.join(details)}" if details else ""
            reply += ". Đây là kết quả đã lưu của bộ tối ưu; trợ lý chỉ diễn giải, không thay đổi phân bổ."
    elif any(marker in folded for marker in ("su kien", "gan nhat", "cap nhat")):
        latest = events[-1] if events else None
        if latest:
            evidence_refs.append(f"event:{latest['event_id']}")
            event_text = EVENT_TEXT.get(latest["event_type"], "đã ghi nhận thay đổi trạng thái")
            source_text = SOURCE_TEXT.get(latest["source"], "hệ thống")
            reply = f"Sự kiện mới nhất: {event_text}, nguồn {source_text}. Mã kỹ thuật vẫn nằm trong phần chi tiết để đối chiếu khi cần."
        else:
            reply = "Yêu cầu này chưa có sự kiện vận hành đã lưu."
    elif any(marker in folded for marker in ("rui ro", "can xu ly", "van de")):
        if request.get("status") in {"NO_FEASIBLE", "SAFE_FAILURE", "REVIEW_REQUIRED"}:
            status_text = REQUEST_STATUS_TEXT.get(request["status"], "cần kiểm tra")
            reply = f"Yêu cầu đang {status_text}. Chưa có bằng chứng để khẳng định một trạm có thể phục vụ."
        elif offers:
            reply = f"Hiện có {len(offers)} phương án đã xác minh. Vẫn cần lưu ý đây chưa phải giữ chỗ và trạng thái trạm có thể thay đổi trước khi tài xế đến."
        else:
            reply = "Chưa có phương án đã xác minh; cần chờ bộ tối ưu hoặc bổ sung dữ liệu còn thiếu."
    else:
        energy = canonical.get("required_energy_kwh")
        connector = canonical.get("connector_type") or "chưa xác định"
        deadline = canonical.get("energy_deadline_at") or "chưa có"
        reply = f"Yêu cầu cần {energy:g} kWh" if isinstance(energy, int | float) else "Yêu cầu chưa có năng lượng chuẩn hóa"
        reply += f", đầu nối {connector}, hạn {deadline}. Hiện có {len(offers)} phương án đã lưu."
    return {"reply": reply, "evidence_refs": evidence_refs, "mode": "GROUNDED_READ_ONLY"}


def enhance_conversation_response(
    response: dict[str, Any],
    *,
    context: dict[str, Any],
    live_completion: LiveConversationCompletion | None,
) -> dict[str, Any]:
    if live_completion is None:
        return response
    try:
        proposed = live_completion(
            {
                "draft_reply": response["reply"],
                "context": context,
                "authority": "READ_ONLY_EXPLANATION",
            }
        )
        reply = proposed.get("reply")
        if not isinstance(reply, str) or not reply.strip() or len(reply) > 1_200:
            return response
        allowed_numbers = set(re.findall(r"\d+(?:[.,]\d+)?", response["reply"]))
        if not set(re.findall(r"\d+(?:[.,]\d+)?", reply)).issubset(allowed_numbers):
            return response
        return {**response, "reply": reply.strip(), "mode": "OPENAI_RESPONSES"}
    except Exception:
        return response


def build_openai_conversation_request(payload: dict[str, Any], *, model: str) -> dict[str, Any]:
    return {
        "model": model,
        "store": False,
        "max_output_tokens": 360,
        "instructions": (
            "Bạn là trợ lý điều phối sạc P-036, hội thoại tiếng Việt tự nhiên và nhiều lượt. "
            "Chỉ dùng context được cung cấp; không tạo số, trạng thái live, feasibility hay cam kết giữ chỗ. "
            "Không ra lệnh thay đổi phân bổ. Nếu thiếu bằng chứng, nói rõ điều đó. "
            "Có thể diễn giải và hỏi tiếp một cách hữu ích thay vì lặp câu mẫu."
        ),
        "input": json.dumps(payload, ensure_ascii=False, sort_keys=True),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "p036_conversation_reply",
                "strict": True,
                "schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {"reply": {"type": "string"}},
                    "required": ["reply"],
                },
            }
        },
    }

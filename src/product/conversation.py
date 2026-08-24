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


_TIME_EXPRESSION = re.compile(
    r"(?P<hour>\d{1,2})\s*(?:(?P<half>rưỡi)|:\s*(?P<minute_colon>\d{2})|h\s*(?P<minute_h>\d{2})?|giờ\s*(?P<minute_word>\d{2})?)\s*(?P<period>sáng|trưa|chiều|tối)?",
    flags=re.IGNORECASE,
)


def _deadline_display(text: str) -> str | None:
    """Return the last natural-language deadline as a stable 24-hour clock value."""
    matches: list[re.Match[str]] = []
    for match in _TIME_EXPRESSION.finditer(text):
        nearby = _fold(text[max(0, match.start() - 40) : min(len(text), match.end() + 30)])
        if any(marker in nearby for marker in ("truoc", "han", "hom nay", "ngay mai", "sang", "trua", "chieu", "toi")):
            matches.append(match)
    if not matches:
        return None

    match = matches[-1]
    hour = int(match.group("hour"))
    minute = int(match.group("minute_colon") or match.group("minute_h") or match.group("minute_word") or (30 if match.group("half") else 0))
    period = _fold(match.group("period") or "")

    # A short follow-up such as "5 giờ hôm nay đây" commonly confirms the
    # earlier "5h chiều nay". Preserve that meridiem instead of turning it
    # into 05:00.
    if not period:
        for earlier in reversed(list(_TIME_EXPRESSION.finditer(text[: match.start()]))):
            if int(earlier.group("hour")) == hour and earlier.group("period"):
                period = _fold(earlier.group("period"))
                break

    if period in {"chieu", "toi"} and 1 <= hour < 12:
        hour += 12
    elif period == "trua" and hour < 12:
        hour = 12
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    return f"{hour:02d}:{minute:02d}"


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
    deadline = _deadline_display(driver_text)
    location = _last_match(
        r"(?:vị trí(?: của tôi)?(?: đang đứng)?|địa chỉ(?: của tôi)?|tôi đang(?: đứng)?)\s*(?:là|ở)\s*([^.!?\n]+)",
        driver_text,
    )
    if not location:
        location = _last_match(
            r"(?:khu vực|vùng|quanh?|gần)\s+(?:quanh?\s+)?([^.!?\n]+)",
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
        "location_query": None,
        "connector_type": connector,
    }


def _missing_conversation_fields(facts: dict[str, Any]) -> list[str]:
    has_energy_need = bool(
        facts.get("required_energy_kwh")
        or (facts.get("vehicle_model") and facts.get("current_soc_percent") and facts.get("target_soc_percent"))
    )
    missing: list[str] = []
    if not has_energy_need:
        missing.append("vehicle_or_energy")
    if not facts.get("deadline"):
        missing.append("deadline")
    if not (facts.get("location_text") or facts.get("location_query")):
        missing.append("location")
    return missing


def _safe_fact_text(value: Any, *, maximum: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())
    return value if value and len(value) <= maximum else None


def enrich_conversation_facts(
    facts: dict[str, Any],
    *,
    turns: list[dict[str, str]],
    live_completion: LiveConversationCompletion | None,
) -> tuple[dict[str, Any], str, str | None]:
    """Let the optional LLM fill missing conversational slots, never operational state."""
    if live_completion is None:
        return facts, "DETERMINISTIC_CONTEXT", None
    try:
        proposed = live_completion({"facts": facts, "turns": turns})
        extracted = proposed.get("facts")
        if not isinstance(extracted, dict):
            return facts, "DETERMINISTIC_CONTEXT", None
        merged = dict(facts)
        if not merged.get("vehicle_model"):
            value = _safe_fact_text(extracted.get("vehicle_model"), maximum=160)
            if value:
                merged["vehicle_model"] = value
        location_text = _safe_fact_text(extracted.get("location_text"), maximum=160)
        current_location_text = _safe_fact_text(merged.get("location_text"), maximum=160)
        if location_text and (
            not current_location_text
            or (_fold(location_text) in _fold(current_location_text) and len(location_text) < len(current_location_text))
        ):
            merged["location_text"] = location_text
        location_query = _safe_fact_text(extracted.get("location_query"), maximum=240)
        if location_query:
            merged["location_query"] = location_query
        for key in ("current_soc_percent", "target_soc_percent"):
            if merged.get(key) is None:
                value = extracted.get(key)
                if isinstance(value, int | float) and 0 <= float(value) <= 100:
                    merged[key] = f"{float(value):g}"
        if merged.get("required_energy_kwh") is None:
            value = extracted.get("required_energy_kwh")
            if isinstance(value, int | float) and 0 < float(value) <= 500:
                merged["required_energy_kwh"] = f"{float(value):g}"
        if not merged.get("connector_type") and extracted.get("connector_type") in {"CCS2", "CHADEMO"}:
            merged["connector_type"] = extracted["connector_type"]
        if not merged.get("deadline"):
            deadline = _safe_fact_text(extracted.get("deadline"), maximum=5)
            if deadline and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", deadline):
                merged["deadline"] = deadline
                driver_text = "\n".join(turn["content"] for turn in turns if turn.get("role") == "driver")
                merged["deadline_at"] = _deadline_at(driver_text, deadline)
        reply = _safe_fact_text(proposed.get("reply"), maximum=600)
        return merged, "OPENAI_FACT_EXTRACTION" if merged != facts else "DETERMINISTIC_CONTEXT", reply
    except Exception:
        return facts, "DETERMINISTIC_CONTEXT", None


def build_conversation_response(
    request: dict[str, Any],
    turns: list[dict[str, str]],
    *,
    facts_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    facts = facts_override or conversation_facts(turns)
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

    missing = _missing_conversation_fields(facts)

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
    if facts.get("location_text") or facts.get("location_query"):
        remembered.append(f"vị trí {facts.get('location_text') or facts.get('location_query')}")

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
            "Mục tiêu là hiểu đủ yêu cầu trong cách nói đời thường và trả lời ngắn, chủ động, không hỏi lại dữ kiện đã có. "
            "Đầu tiên trích xuất đầy đủ dữ kiện người dùng đã nói qua nhiều lượt vào facts. "
            "Hiểu thời gian Việt Nam tự nhiên: '5 rưỡi chiều hôm nay' là 17:30 hôm nay; 'mai', 'tối nay', 'trưa' phải theo múi giờ Việt Nam. "
            "Hiểu khu vực viết thường, thiếu dấu hoặc tên gọi tắt như 'quanh hoàng mai', 'VinUni'. "
            "Kiểm tra completeness trước khi trả về: mọi dữ kiện đã nhắc trong reply phải có facts tương ứng; "
            "ví dụ nếu reply nói 17:30 thì facts.deadline phải là '17:30'. "
            "Khi đã có xe, pin hiện tại, pin mục tiêu, hạn và khu vực thì yêu cầu đã đủ để chuyển sang bước xác nhận địa điểm; "
            "không đòi đầu nối hoặc kWh vì hệ thống sẽ suy ra từ xe. "
            "Nếu người dùng nói tên viết tắt như VinUni, chỉ tạo location_query để geocoder tìm kiếm; "
            "không tạo tọa độ, không khẳng định địa chỉ hoặc chọn kết quả geocoder. "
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
                    "properties": {
                        "reply": {"type": "string"},
                        "facts": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "vehicle_model": {"type": ["string", "null"]},
                                "current_soc_percent": {"type": ["number", "null"]},
                                "target_soc_percent": {"type": ["number", "null"]},
                                "required_energy_kwh": {"type": ["number", "null"]},
                                "deadline": {"type": ["string", "null"]},
                                "location_text": {"type": ["string", "null"]},
                                "location_query": {"type": ["string", "null"]},
                                "connector_type": {"type": ["string", "null"], "enum": ["CCS2", "CHADEMO", None]},
                            },
                            "required": [
                                "vehicle_model", "current_soc_percent", "target_soc_percent", "required_energy_kwh",
                                "deadline", "location_text", "location_query", "connector_type",
                            ],
                        },
                    },
                    "required": ["reply", "facts"],
                },
            }
        },
    }

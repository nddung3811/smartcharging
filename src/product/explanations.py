from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

LiveCompletion = Callable[[dict[str, Any]], dict[str, Any]]


def build_offer_fact_bundle(request: dict[str, Any], station_id: str) -> dict[str, Any]:
    offers = tuple(dict(item) for item in (request.get("projection") or {}).get("offers", ()))
    offer = next((item for item in offers if item.get("station_id") == station_id), None)
    if offer is None:
        raise LookupError("verified offer not found")
    if offer.get("status") != "VERIFIED_FEASIBLE":
        raise ValueError("only a verified offer can be explained")
    station = dict(offer.get("station") or {})
    economics = dict(offer.get("economic") or {})
    canonical = dict((request.get("projection") or {}).get("canonical_request") or {})
    return {
        "request_id": request["request_id"],
        "request_version": request["version"],
        "station_id": station_id,
        "station_name": station.get("name") or station_id,
        "recommendation_label": offer.get("recommendation_label"),
        "verification_status": offer.get("verification_status"),
        "travel_time_min": offer.get("travel_time_min", offer.get("travel_minutes")),
        "road_distance_km": offer.get("road_distance_km"),
        "charger_power_kw": offer.get("charger_power_kw"),
        "connector": offer.get("connector"),
        "completion_minute": offer.get("completion_minute"),
        "energy_deadline_at": canonical.get("energy_deadline_at"),
        "estimated_cost_vnd": economics.get("estimated_procurement_cost"),
        "economic_rank": economics.get("economic_rank"),
        "routing_source": offer.get("routing_source"),
        "operational_state_provenance": offer.get("operational_state_provenance"),
        "source_version": offer.get("source_version"),
    }


def explain_offer(
    fact_bundle: dict[str, Any],
    *,
    live_completion: LiveCompletion | None = None,
) -> dict[str, Any]:
    fallback = _deterministic_explanation(fact_bundle)
    if live_completion is None:
        return fallback
    try:
        proposed = live_completion(_llm_safe_bundle(fact_bundle))
        summary = _safe_text(proposed.get("summary"))
        reasons = tuple(_safe_text(item) for item in proposed.get("reasons", ()))
        reasons = tuple(item for item in reasons if item)
        if not summary or not reasons or _contains_number(summary) or any(_contains_number(item) for item in reasons):
            return fallback
        return {
            **fallback,
            "mode": "OPENAI_RESPONSES",
            "summary": summary,
            "reasons": list(reasons[:3]),
        }
    except Exception:
        return fallback


def build_openai_request(fact_bundle: dict[str, Any], *, model: str) -> dict[str, Any]:
    return {
        "model": model,
        "store": False,
        "max_output_tokens": 240,
        "instructions": (
            "Bạn là trợ lý cho tài xế xe điện. Chỉ diễn giải các facts được cung cấp. "
            "Không quyết định tính khả thi, không thêm số, không lặp lại số, không suy diễn trạng thái live. "
            "Viết tiếng Việt tự nhiên, ngắn và hữu ích."
        ),
        "input": json.dumps(fact_bundle, ensure_ascii=False, sort_keys=True),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "driver_offer_explanation",
                "strict": True,
                "schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "summary": {"type": "string"},
                        "reasons": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 3,
                            "items": {"type": "string"},
                        },
                    },
                    "required": ["summary", "reasons"],
                },
            }
        },
    }


def parse_openai_response(payload: dict[str, Any]) -> dict[str, Any]:
    for item in payload.get("output", ()):
        if item.get("type") != "message":
            continue
        for content in item.get("content", ()):
            if content.get("type") == "output_text" and isinstance(content.get("text"), str):
                decoded = json.loads(content["text"])
                if isinstance(decoded, dict):
                    return decoded
    raise ValueError("OpenAI response did not contain structured output text")


def _deterministic_explanation(facts: dict[str, Any]) -> dict[str, Any]:
    label = str(facts.get("recommendation_label") or "").casefold()
    if "tiết kiệm" in label:
        summary = "Phương án này nổi bật về chi phí trong nhóm đã được kiểm tra."
    elif "gần" in label:
        summary = "Phương án này giúp rút ngắn quãng đường di chuyển trong nhóm đã được kiểm tra."
    elif "chờ" in label:
        summary = "Phương án này ưu tiên giảm thời gian chờ trước khi bắt đầu sạc."
    else:
        summary = "Phương án này cân bằng thời gian di chuyển, thời điểm hoàn tất và chi phí ước tính."
    reasons = ["Khả năng phục vụ đã được kiểm tra trên cùng trạng thái nguồn với các phương án còn lại."]
    if facts.get("energy_deadline_at") and facts.get("completion_minute") is not None:
        reasons.append("Lịch dự kiến đáp ứng hạn hoàn tất đã lưu trong yêu cầu.")
    if facts.get("estimated_cost_vnd") is not None:
        reasons.append("Chi phí hiển thị đến từ cùng bộ dữ liệu giá dùng để xếp hạng, không phải số do trợ lý tự tạo.")
    return {
        "mode": "DETERMINISTIC_FALLBACK",
        "summary": summary,
        "reasons": reasons,
        "facts": facts,
    }


def _llm_safe_bundle(facts: dict[str, Any]) -> dict[str, Any]:
    # Exact numeric facts remain rendered by deterministic UI components. The
    # model receives only qualitative evidence so it cannot alter displayed values.
    return {
        "recommendation_label": facts.get("recommendation_label"),
        "verified": facts.get("verification_status") == "PASS",
        "deadline_present": bool(facts.get("energy_deadline_at")),
        "cost_evidence_present": facts.get("estimated_cost_vnd") is not None,
        "routing_evidence_present": bool(facts.get("routing_source")),
        "runtime_provenance": facts.get("operational_state_provenance"),
    }


def _safe_text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _contains_number(value: str) -> bool:
    return re.search(r"\d", value) is not None

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from typing import Any
from urllib.request import Request, urlopen

NotificationCompletion = Callable[[dict[str, Any]], dict[str, Any]]


def render_notification(
    *,
    title: str,
    body: str,
    facts: dict[str, Any],
    live_completion: NotificationCompletion | None,
) -> tuple[str, str, str]:
    if live_completion is None:
        return title, body, "FALLBACK"
    try:
        proposed = live_completion({"fallback_title": title, "fallback_body": body, "facts": facts})
        rendered_title = proposed.get("title")
        rendered_body = proposed.get("body")
        if not isinstance(rendered_title, str) or not isinstance(rendered_body, str):
            return title, body, "FALLBACK"
        if not rendered_title.strip() or not rendered_body.strip() or len(rendered_body) > 600:
            return title, body, "FALLBACK"
        allowed_numbers = set(re.findall(r"\d+(?:[.,]\d+)?", json.dumps(facts, ensure_ascii=False)))
        rendered_numbers = set(re.findall(r"\d+(?:[.,]\d+)?", rendered_title + " " + rendered_body))
        if not rendered_numbers.issubset(allowed_numbers):
            return title, body, "FALLBACK"
        return rendered_title.strip(), rendered_body.strip(), "LLM"
    except Exception:
        return title, body, "FALLBACK"


def live_notification_completion() -> NotificationCompletion | None:
    enabled = os.getenv("P036_NOTIFICATION_LLM_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    if not enabled or os.getenv("P036_LLM_MODE", "deterministic").lower() != "live":
        return None
    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        return None
    model = os.getenv("P036_LLM_MODEL", "gpt-4o-mini")

    def complete(payload: dict[str, Any]) -> dict[str, Any]:
        request_body = {
            "model": model,
            "store": False,
            "max_output_tokens": 220,
            "instructions": (
                "Viết lại thông báo sạc xe bằng tiếng Việt ngắn, tự nhiên. Chỉ dùng facts đã cung cấp; "
                "không thêm số, nguyên nhân, cam kết giữ chỗ hay trạng thái mới."
            ),
            "input": json.dumps(payload, ensure_ascii=False),
            "text": {"format": {"type": "json_schema", "name": "notification_copy", "strict": True,
                "schema": {"type": "object", "additionalProperties": False,
                    "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
                    "required": ["title", "body"]}}},
        }
        request = Request(
            "https://api.openai.com/v1/responses",
            data=json.dumps(request_body, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        timeout = max(1.0, float(os.getenv("P036_NOTIFICATION_LLM_TIMEOUT_SECONDS", "6")))
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 -- fixed official endpoint
            result = json.loads(response.read())
        text = result.get("output_text")
        if not isinstance(text, str):
            for item in result.get("output", []):
                for content in item.get("content", []):
                    if isinstance(content.get("text"), str):
                        text = content["text"]
                        break
        return json.loads(text or "{}")

    return complete

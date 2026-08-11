import json
from typing import Any


def encode_sse(event: str, data: dict[str, Any]) -> str:
    """Encode one named Server-Sent Event with a JSON payload."""

    payload = json.dumps(data, ensure_ascii=False, default=str, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def extract_text_content(content: Any) -> str:
    """Return public text from a LangChain content value, ignoring other blocks."""

    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""

    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") in {"text", "output_text"}:
            text = block.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts)


__all__ = ["encode_sse", "extract_text_content"]

import json

from src.streaming.events import encode_sse, extract_text_content


def test_encode_sse_uses_named_json_event() -> None:
    encoded = encode_sse("token", {"text": "Xin chào"})

    assert encoded.startswith("event: token\ndata: ")
    assert encoded.endswith("\n\n")
    assert json.loads(encoded.split("data: ", 1)[1]) == {"text": "Xin chào"}


def test_extract_text_content_ignores_non_text_blocks() -> None:
    content = [
        {"type": "text", "text": "Xin "},
        {"type": "tool_call", "args": {"secret": "hidden"}},
        {"type": "output_text", "text": "chào"},
    ]

    assert extract_text_content(content) == "Xin chào"


"""Chuyển giọng nói thành chữ cho khung chat, hiểu cả tiếng Việt lẫn tiếng Anh.

Vì sao không dùng Web Speech API của trình duyệt: nó chỉ nhận đúng MỘT ngôn ngữ
mỗi lần nghe. Đặt ``vi-VN`` thì từ tiếng Anh bị phiên âm sai, đặt ``en-US`` thì
tiếng Việt hỏng. Tài xế Việt Nam nói lẫn lộn là chuyện bình thường — "tìm trạm
fast charging gần đây", "sạc lên 80 phần trăm" — nên cần một mô hình xử lý được
câu trộn ngôn ngữ trong cùng một lần nói.

Chỉ nhận âm thanh rồi trả chữ. Không lưu file, không ghi database.
"""

from __future__ import annotations

import logging

import httpx

from src.core.config import settings

logger = logging.getLogger(__name__)

# Định dạng trình duyệt thường tạo ra qua MediaRecorder, cộng vài định dạng phổ
# biến khác để người dùng tải file lên cũng dùng được.
ALLOWED_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "audio/webm",
        "audio/ogg",
        "audio/mp4",
        "audio/mpeg",
        "audio/mpga",
        "audio/wav",
        "audio/x-wav",
        "audio/m4a",
        "audio/x-m4a",
        "audio/flac",
    }
)

# Whisper đoán ngôn ngữ khá tốt, nhưng gợi ý trước bối cảnh giúp nó viết đúng
# các danh từ riêng và thuật ngữ hay gặp trong ứng dụng này. Nếu không gợi ý,
# "VF 8" dễ thành "vê ép tám", "kW" thành "ki lô oát".
DOMAIN_PROMPT = (
    "Cuộc hội thoại về sạc xe điện VinFast tại Việt Nam. "
    "Có thể lẫn tiếng Anh và tiếng Việt trong cùng một câu. "
    "Thuật ngữ thường gặp: VinFast, VF 3, VF 5, VF 6, VF 7, VF 8, VF 9, "
    "V-Green, kW, kWh, SoC, phần trăm pin, sạc nhanh, fast charging, "
    "trạm sạc, đầu nối, CCS2, AC, DC."
)


class SpeechToTextError(RuntimeError):
    """Không nhận dạng được — nơi gọi quyết định cách báo cho người dùng."""


class SpeechToTextUnavailableError(SpeechToTextError):
    """Tính năng bị tắt hoặc chưa cấu hình khoá."""


async def transcribe(audio: bytes, filename: str, content_type: str) -> str:
    """Trả về nội dung người dùng vừa nói, dạng văn bản thuần."""

    if not settings.speech_to_text_enabled:
        raise SpeechToTextUnavailableError("Tính năng nhập bằng giọng nói đang tắt")

    api_key = settings.openai_api_key
    if api_key is None or not api_key.get_secret_value().strip():
        # Khoá dùng chung với LLM. Chạy DeepSeek mà không khai OPENAI_API_KEY
        # thì rơi vào đây — báo rõ để người vận hành biết phải thêm gì.
        raise SpeechToTextUnavailableError(
            "Chưa cấu hình OPENAI_API_KEY nên chưa dùng được nhập bằng giọng nói"
        )

    if not audio:
        raise SpeechToTextError("Không nhận được dữ liệu âm thanh")

    url = f"{settings.speech_to_text_base_url.rstrip('/')}/audio/transcriptions"
    try:
        async with httpx.AsyncClient(
            timeout=settings.speech_to_text_timeout_seconds
        ) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
                files={"file": (filename, audio, content_type)},
                data={
                    "model": settings.speech_to_text_model,
                    # Cố tình KHÔNG khoá "language": để trống thì Whisper tự
                    # nhận diện, nhờ vậy câu trộn Việt–Anh mới ra đúng. Ép
                    # language=vi sẽ kéo mọi từ tiếng Anh về phiên âm tiếng Việt.
                    "prompt": DOMAIN_PROMPT,
                    "response_format": "json",
                    # Nhiệt độ 0: cần bám sát điều người dùng nói, không sáng tạo.
                    "temperature": "0",
                },
            )
    except httpx.TimeoutException as exc:
        raise SpeechToTextError("Nhận dạng giọng nói quá lâu, hãy thử lại") from exc
    except httpx.HTTPError as exc:
        logger.warning("Speech-to-text transport failed: %s", exc)
        raise SpeechToTextError("Không kết nối được dịch vụ nhận dạng giọng nói") from exc

    if response.status_code != 200:
        # Không đưa nội dung lỗi của nhà cung cấp ra ngoài: nó có thể lộ thông
        # tin cấu hình. Ghi log cho người vận hành, trả câu chung cho người dùng.
        logger.warning(
            "Speech-to-text provider returned %s: %s",
            response.status_code,
            response.text[:300],
        )
        raise SpeechToTextError("Không nhận dạng được giọng nói, hãy thử lại")

    try:
        text = str(response.json().get("text") or "").strip()
    except ValueError as exc:
        raise SpeechToTextError("Kết quả nhận dạng không đọc được") from exc

    if not text:
        raise SpeechToTextError("Không nghe rõ nội dung, bạn thử nói lại nhé")
    return text


__all__ = [
    "ALLOWED_CONTENT_TYPES",
    "SpeechToTextError",
    "SpeechToTextUnavailableError",
    "transcribe",
]

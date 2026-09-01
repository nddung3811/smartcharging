"""Realtime speech-to-text cho khung chat, hiểu tiếng Việt lẫn tiếng Anh.

Vì sao không dùng Web Speech API của trình duyệt: nó chỉ nhận đúng MỘT ngôn ngữ
mỗi lần nghe. Đặt ``vi-VN`` thì từ tiếng Anh bị phiên âm sai, đặt ``en-US`` thì
tiếng Việt hỏng. Tài xế Việt Nam nói lẫn lộn là chuyện bình thường — "tìm trạm
fast charging gần đây", "sạc lên 80 phần trăm" — nên cần một mô hình xử lý được
câu trộn ngôn ngữ trong cùng một lần nói.

Âm thanh đi trực tiếp từ browser tới OpenAI qua WebRTC. Backend chỉ cấp
ephemeral token đã bind với cấu hình session; không nhận hoặc lưu file audio.
"""

from __future__ import annotations

import hashlib
import logging
import uuid

import httpx

from src.core.config import settings

logger = logging.getLogger(__name__)

SPEECH_TO_TEXT_BASE_URL = "https://api.openai.com/v1"
SPEECH_TO_TEXT_TIMEOUT_SECONDS = 30.0
SPEECH_TO_TEXT_LANGUAGES = ["vi", "en"]
SPEECH_TO_TEXT_KEYWORDS = [
    "SmartCharging",
    "VinFast",
    "VF 3",
    "VF 5",
    "VF 6",
    "VF 7",
    "VF 8",
    "VF 9",
    "V-Green",
    "kW",
    "kWh",
    "SoC",
    "CCS2",
    "AC",
    "DC",
    "fast charging",
    "trạm sạc",
    "bán kính",
    "phần trăm pin",
    "lịch sạc",
    "phiên sạc",
    "sạc ngay",
    "thời gian đến",
]
SPEECH_TO_TEXT_DELAY = "low"
REALTIME_RETRYABLE_STATUS_CODES = {502, 503, 504}

# Gợi ý trước bối cảnh giúp model viết đúng
# các danh từ riêng và thuật ngữ hay gặp trong ứng dụng này. Nếu không gợi ý,
# "VF 8" dễ thành "vê ép tám", "kW" thành "ki lô oát".
DOMAIN_PROMPT = (
    "Đây là lời người dùng nói với trợ lý SmartCharging về xe điện và sạc xe "
    "tại Việt Nam. Nội dung thường là tìm trạm hoặc đường đi, hỏi trạm còn chỗ, "
    "tạo yêu cầu sạc, nêu vị trí, dòng xe, mức pin hiện tại và mục tiêu, bán kính, "
    "thời hạn, chi phí, lịch sạc hoặc trạng thái phiên sạc. Người dùng có thể nói "
    "trộn tiếng Việt và tiếng Anh trong cùng một câu. Hãy chép lại đúng lời nói, "
    "không trả lời và không dịch; giữ chính xác tên riêng, địa điểm, số, giờ, ngày, "
    "phần trăm và đơn vị. Thuật ngữ thường gặp: VinFast, VF 3, VF 5, VF 6, VF 7, "
    "VF 8, VF 9, V-Green, kW, kWh, SoC, sạc nhanh, fast charging, trạm sạc, "
    "đầu nối, CCS2, AC và DC."
)


class SpeechToTextError(RuntimeError):
    """Không nhận dạng được — nơi gọi quyết định cách báo cho người dùng."""


class SpeechToTextUnavailableError(SpeechToTextError):
    """Tính năng bị tắt hoặc chưa cấu hình khoá."""


def _api_key() -> str:
    api_key = settings.openai_api_key
    if api_key is None or not api_key.get_secret_value().strip():
        raise SpeechToTextUnavailableError(
            "Chưa cấu hình OPENAI_API_KEY nên chưa dùng được nhập bằng giọng nói"
        )
    return api_key.get_secret_value()


def _realtime_session() -> dict[str, object]:
    """Build the server-controlled configuration bound to an ephemeral token."""

    transcription = {
        "model": settings.speech_to_text_model,
        "prompt": DOMAIN_PROMPT,
        "keywords": SPEECH_TO_TEXT_KEYWORDS,
        "languages": SPEECH_TO_TEXT_LANGUAGES,
        "delay": SPEECH_TO_TEXT_DELAY,
    }
    session = {
        "type": "transcription",
        "audio": {
            "input": {
                "transcription": transcription,
                # gpt-live-transcribe currently rejects server_vad. The browser
                # detects one second of silence and commits the buffered turn.
                "turn_detection": None,
            }
        },
    }
    return session


async def create_realtime_client_secret(user_id: uuid.UUID) -> str:
    """Mint a short-lived browser token for a configured transcription session."""

    safety_id = hashlib.sha256(str(user_id).encode()).hexdigest()
    url = f"{SPEECH_TO_TEXT_BASE_URL}/realtime/client_secrets"
    try:
        async with httpx.AsyncClient(
            timeout=SPEECH_TO_TEXT_TIMEOUT_SECONDS
        ) as client:
            response = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {_api_key()}",
                    "OpenAI-Safety-Identifier": safety_id,
                },
                json={"session": _realtime_session()},
            )
    except httpx.TimeoutException as exc:
        raise SpeechToTextError("Kết nối nhận dạng realtime quá lâu") from exc
    except httpx.HTTPError as exc:
        logger.warning("Realtime speech-to-text transport failed: %s", exc)
        raise SpeechToTextError("Không kết nối được dịch vụ nhận dạng realtime") from exc

    if response.status_code not in {200, 201}:
        logger.warning(
            "Realtime speech-to-text provider returned %s: %s",
            response.status_code,
            response.text[:300],
        )
        if response.status_code in REALTIME_RETRYABLE_STATUS_CODES:
            raise SpeechToTextError(
                "Dịch vụ nhận dạng giọng nói đang tạm thời quá tải, hãy thử lại"
            )
        raise SpeechToTextError("Không khởi tạo được nhận dạng giọng nói realtime")
    try:
        payload = response.json()
    except ValueError as exc:
        raise SpeechToTextError("Phản hồi khởi tạo nhận dạng không hợp lệ") from exc
    if not isinstance(payload, dict):
        raise SpeechToTextError("Phản hồi khởi tạo nhận dạng không hợp lệ")
    secret = str(payload.get("value") or "").strip()
    if not secret:
        raise SpeechToTextError("Không nhận được token nhận dạng realtime")
    return secret


__all__ = [
    "SpeechToTextError",
    "SpeechToTextUnavailableError",
    "create_realtime_client_secret",
]

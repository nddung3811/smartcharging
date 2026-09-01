"""Chuyển giọng nói thành chữ cho khung chat, hiểu cả tiếng Việt lẫn tiếng Anh.

Vì sao không dùng Web Speech API của trình duyệt: nó chỉ nhận đúng MỘT ngôn ngữ
mỗi lần nghe. Đặt ``vi-VN`` thì từ tiếng Anh bị phiên âm sai, đặt ``en-US`` thì
tiếng Việt hỏng. Tài xế Việt Nam nói lẫn lộn là chuyện bình thường — "tìm trạm
fast charging gần đây", "sạc lên 80 phần trăm" — nên cần một mô hình xử lý được
câu trộn ngôn ngữ trong cùng một lần nói.

Chỉ nhận âm thanh rồi trả chữ. Không lưu file, không ghi database.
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
SPEECH_TO_TEXT_MAX_BYTES = 8 * 1024 * 1024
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
        secret = str(response.json().get("value") or "").strip()
    except ValueError as exc:
        raise SpeechToTextError("Phản hồi khởi tạo nhận dạng không hợp lệ") from exc
    if not secret:
        raise SpeechToTextError("Không nhận được token nhận dạng realtime")
    return secret


async def transcribe(audio: bytes, filename: str, content_type: str) -> str:
    """Trả về nội dung người dùng vừa nói, dạng văn bản thuần."""

    api_key = _api_key()

    if not audio:
        raise SpeechToTextError("Không nhận được dữ liệu âm thanh")

    url = f"{SPEECH_TO_TEXT_BASE_URL}/audio/transcriptions"
    try:
        async with httpx.AsyncClient(
            timeout=SPEECH_TO_TEXT_TIMEOUT_SECONDS
        ) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}"},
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
    "create_realtime_client_secret",
    "transcribe",
]

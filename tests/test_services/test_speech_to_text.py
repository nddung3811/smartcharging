import uuid

import httpx
import pytest
from pydantic import SecretStr

from src.core.config import settings
from src.services.speech_to_text import SpeechToTextError, create_realtime_client_secret


@pytest.mark.asyncio
async def test_create_realtime_client_secret_uses_model_hints_and_manual_commit(
    monkeypatch,
):
    captured = {}

    class FakeClient:
        def __init__(self, **kwargs):
            captured["client"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, **kwargs):
            captured["url"] = url
            captured["request"] = kwargs
            return httpx.Response(201, json={"value": "ephemeral-token"})

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("test-key"))
    monkeypatch.setattr(settings, "speech_to_text_model", "gpt-live-transcribe")

    token = await create_realtime_client_secret(uuid.uuid4())

    assert token == "ephemeral-token"
    assert captured["url"].endswith("/realtime/client_secrets")
    session = captured["request"]["json"]["session"]
    transcription = session["audio"]["input"]["transcription"]
    assert transcription["model"] == "gpt-live-transcribe"
    assert transcription["languages"] == ["vi", "en"]
    assert "VinFast" in transcription["keywords"]
    assert "SmartCharging" in transcription["keywords"]
    assert "SoC" in transcription["keywords"]
    assert "CCS2" in transcription["keywords"]
    assert transcription["delay"] == "low"
    assert session["audio"]["input"]["turn_detection"] is None
    assert "OpenAI-Safety-Identifier" in captured["request"]["headers"]


@pytest.mark.asyncio
async def test_create_realtime_client_secret_reports_gateway_timeout(monkeypatch):

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return httpx.Response(504, text="")

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("test-key"))

    with pytest.raises(Exception, match="tạm thời quá tải"):
        await create_realtime_client_secret(uuid.uuid4())


@pytest.mark.asyncio
async def test_create_realtime_client_secret_rejects_non_object_json(monkeypatch):
    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return httpx.Response(201, json=[])

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("test-key"))

    with pytest.raises(SpeechToTextError, match="Phản hồi khởi tạo.*không hợp lệ"):
        await create_realtime_client_secret(uuid.uuid4())

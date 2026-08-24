import pytest

from src.product.runtime_config import RuntimeConfig, cors_origins


def test_production_configuration_rejects_unsafe_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./data/app.db")
    monkeypatch.setenv("CORS_ORIGINS", "*")
    monkeypatch.delenv("P036_SESSION_SIGNING_KEY", raising=False)
    monkeypatch.delenv("P036_OSRM_BASE_URL", raising=False)
    monkeypatch.delenv("P036_GEOCODER_BASE_URL", raising=False)

    with pytest.raises(RuntimeError):
        RuntimeConfig.from_environment().validate()


def test_production_configuration_accepts_explicit_private_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://p036:secret@postgres:5432/p036")
    monkeypatch.setenv("CORS_ORIGINS", "https://p036.example.com,https://ops.p036.example.com/")
    monkeypatch.setenv("P036_SESSION_SIGNING_KEY", "a-production-signing-key-longer-than-32-bytes")
    monkeypatch.setenv("P036_OSRM_BASE_URL", "http://osrm:5000/")
    monkeypatch.setenv("P036_GEOCODER_BASE_URL", "http://geocoder:8080/")
    monkeypatch.setenv("P036_OPERATOR_PASSWORD", "a-strong-operator-password")
    monkeypatch.setenv("P036_OPERATOR_USERNAME", "operator@example.com")

    config = RuntimeConfig.from_environment()
    config.validate()

    assert cors_origins() == ["https://p036.example.com", "https://ops.p036.example.com"]
    assert config.osrm_base_url == "http://osrm:5000"
    assert config.geocoder_base_url == "http://geocoder:8080"


def test_live_llm_requires_credential_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://p036:secret@postgres:5432/p036")
    monkeypatch.setenv("CORS_ORIGINS", "https://p036.example.com")
    monkeypatch.setenv("P036_SESSION_SIGNING_KEY", "a-production-signing-key-longer-than-32-bytes")
    monkeypatch.setenv("P036_OSRM_BASE_URL", "http://osrm:5000")
    monkeypatch.setenv("P036_GEOCODER_BASE_URL", "http://geocoder:8080")
    monkeypatch.setenv("P036_OPERATOR_PASSWORD", "a-strong-operator-password")
    monkeypatch.setenv("P036_OPERATOR_USERNAME", "operator@example.com")
    monkeypatch.setenv("P036_CONVERSATION_LLM_ENABLED", "true")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        RuntimeConfig.from_environment().validate()

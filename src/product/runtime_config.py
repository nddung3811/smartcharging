from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlparse


def _environment() -> str:
    return os.getenv("APP_ENV", "development").strip().lower()


def cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    if not origins:
        raise RuntimeError("CORS_ORIGINS must contain at least one origin")
    if _environment() == "production" and "*" in origins:
        raise RuntimeError("CORS_ORIGINS cannot contain '*' in production")
    for origin in origins:
        parsed = urlparse(origin)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise RuntimeError(f"invalid CORS origin: {origin}")
    return origins


@dataclass(frozen=True)
class RuntimeConfig:
    app_env: str
    database_url: str
    session_signing_key: str
    osrm_base_url: str
    geocoder_base_url: str
    llm_mode: str
    conversation_llm_enabled: bool
    explanation_llm_enabled: bool
    operator_auth_enabled: bool
    operator_username: str
    operator_password: str
    anonymous_driver_enabled: bool

    @classmethod
    def from_environment(cls) -> RuntimeConfig:
        return cls(
            app_env=_environment(),
            database_url=os.getenv("DATABASE_URL", "sqlite:///./data/app.db").strip(),
            session_signing_key=os.getenv("P036_SESSION_SIGNING_KEY", ""),
            osrm_base_url=os.getenv("P036_OSRM_BASE_URL", "").rstrip("/"),
            geocoder_base_url=os.getenv("P036_GEOCODER_BASE_URL", "").rstrip("/"),
            llm_mode=os.getenv("P036_LLM_MODE", "deterministic").strip().lower(),
            conversation_llm_enabled=os.getenv("P036_CONVERSATION_LLM_ENABLED", "false").lower() == "true",
            explanation_llm_enabled=os.getenv("P036_DRIVER_EXPLANATION_LLM_ENABLED", "false").lower() == "true",
            operator_auth_enabled=os.getenv("P036_OPERATOR_AUTH_ENABLED", "true").lower() == "true",
            operator_username=os.getenv("P036_OPERATOR_USERNAME", ""),
            operator_password=os.getenv("P036_OPERATOR_PASSWORD", ""),
            anonymous_driver_enabled=os.getenv("P036_ALLOW_ANONYMOUS_DRIVER", "false").lower() == "true",
        )

    def validate(self) -> None:
        cors_origins()
        if self.app_env != "production":
            return
        missing: list[str] = []
        if self.database_url.startswith("sqlite"):
            missing.append("DATABASE_URL must use PostgreSQL")
        if len(self.session_signing_key.encode("utf-8")) < 32:
            missing.append("P036_SESSION_SIGNING_KEY must contain at least 32 bytes")
        if not self.osrm_base_url:
            missing.append("P036_OSRM_BASE_URL is required")
        if not self.geocoder_base_url:
            missing.append("P036_GEOCODER_BASE_URL is required")
        if not self.operator_auth_enabled:
            missing.append("P036_OPERATOR_AUTH_ENABLED must be true")
        if not self.operator_username.strip():
            missing.append("P036_OPERATOR_USERNAME is required")
        if len(self.operator_password) < 12:
            missing.append("P036_OPERATOR_PASSWORD must contain at least 12 characters")
        if self.anonymous_driver_enabled:
            missing.append("P036_ALLOW_ANONYMOUS_DRIVER must be false")
        if (self.conversation_llm_enabled or self.explanation_llm_enabled) and not os.getenv("OPENAI_API_KEY"):
            missing.append("OPENAI_API_KEY is required when an LLM feature is enabled")
        if missing:
            raise RuntimeError("invalid production configuration: " + "; ".join(missing))

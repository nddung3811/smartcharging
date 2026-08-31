from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Cấu hình toàn cục của ứng dụng."""

    app_name: str = Field(default="EV Charging Agent")
    app_version: str = "0.1.0"
    app_env: Literal["development", "testing", "production"] = Field(
        default="development"
    )
    debug: bool = Field(default=False, validation_alias="APP_DEBUG")
    sql_echo: bool = Field(default=False, validation_alias="SQL_ECHO")

    api_v1_prefix: str = "/api/v1"
    docs_url: str | None = "/docs"
    redoc_url: str | None = "/redoc"
    openapi_url: str | None = "/openapi.json"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    )

    llm_provider: Literal["deepseek", "openai"] = Field(default="deepseek")
    deepseek_api_key: SecretStr | None = Field(
        default=None, validation_alias="DEEPSEEK_API_KEY"
    )
    deepseek_model: str = Field(default="deepseek-v4-flash", min_length=1)
    deepseek_base_url: str = Field(default="https://api.deepseek.com/")
    openai_api_key: SecretStr | None = Field(
        default=None, validation_alias="OPENAI_API_KEY"
    )
    openai_model: str = Field(default="gpt-4o-mini", min_length=1)
    openai_temperature: float = Field(default=0, ge=0, le=2)

    # Nhận dạng giọng nói cho khung chat. Whisper hiểu được câu trộn tiếng Việt
    # với tiếng Anh — thứ Web Speech API của trình duyệt không làm được vì nó
    # chỉ nhận đúng một ngôn ngữ mỗi lần nghe.
    speech_to_text_enabled: bool = Field(default=True)
    speech_to_text_model: str = Field(default="whisper-1", min_length=1)
    speech_to_text_base_url: str = Field(default="https://api.openai.com/v1")
    # Chặn file quá lớn ngay tại cửa: một câu nói vài giây chỉ nặng vài trăm KB.
    speech_to_text_max_bytes: int = Field(default=8 * 1024 * 1024, gt=0)
    speech_to_text_timeout_seconds: float = Field(default=30.0, gt=0, le=120)

    database_url: str

    mapbox_api_key: SecretStr = Field(validation_alias="MAPBOX_API_KEY")
    mapbox_api_base_url: str = "https://api.mapbox.com"
    routing_timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    routing_candidate_limit: int = Field(default=24, ge=1, le=24)

    overload_trigger_ratio: float = Field(default=0.90, gt=0, le=1.5)
    overload_safe_ratio: float = Field(default=0.85, gt=0, le=1.0)
    overload_debounce_ticks: int = Field(default=3, ge=1, le=20)
    overload_telemetry_max_age_seconds: int = Field(default=120, ge=5, le=3600)
    overload_min_power_kw: float = Field(default=10, gt=0, le=100)
    overload_approval_reminder_minutes: int = Field(default=10, ge=1, le=120)
    schedule_reminder_minutes: int = Field(default=15, ge=1, le=180)
    reservation_hold_minutes: int = Field(default=15, ge=1, le=120)
    reservation_buffer_ratio: float = Field(default=0.20, gt=0, le=1)
    reservation_buffer_min_minutes: int = Field(default=10, ge=1, le=60)
    reservation_buffer_max_minutes: int = Field(default=20, ge=1, le=120)
    hold_expiring_reminder_minutes: int = Field(default=10, ge=1, le=60)
    full_charge_reminder_minutes: int = Field(default=10, ge=1, le=60)
    reservation_extension_fee_vnd_per_minute: int = Field(
        default=1000, ge=0, le=100000
    )
    reservation_extension_max_total_minutes: int = Field(default=30, ge=1, le=120)
    proposal_ttl_seconds: int = Field(default=180, ge=30, le=3600)
    verified_top_k: int = Field(default=3, ge=1, le=10)
    verified_solve_limit_seconds: float = Field(default=8.0, gt=0, le=60)
    verified_candidate_station_limit: int = Field(default=5, ge=1, le=24)
    demo_capability_profile_version: str = Field(default="p036-demo-capability-v1", min_length=1)
    demo_ac_charger_type_code: str = Field(default="VF_AC_11_2", min_length=1)
    demo_dc_charger_type_code: str = Field(default="VF_DC_60_2", min_length=1)
    demo_missing_power_charger_type_code: str = Field(default="VF_AC_11_2", min_length=1)

    jwt_secret_key: SecretStr = Field(
        default=SecretStr("development-only-change-this-secret")
    )
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_expire_minutes: int = Field(default=60, gt=0)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def validate_runtime_secrets(self) -> "Settings":
        provider_key = (
            self.deepseek_api_key
            if self.llm_provider == "deepseek"
            else self.openai_api_key
        )
        if provider_key is None or not provider_key.get_secret_value().strip():
            variable = (
                "DEEPSEEK_API_KEY"
                if self.llm_provider == "deepseek"
                else "OPENAI_API_KEY"
            )
            raise ValueError(f"{variable} must be configured for LLM_PROVIDER")
        if (
            self.app_env == "production"
            and self.jwt_secret_key.get_secret_value()
            == "development-only-change-this-secret"
        ):
            raise ValueError("JWT_SECRET_KEY must be configured in production")
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """
    Tạo và cache đối tượng Settings.

    Settings chỉ được khởi tạo một lần trong mỗi Python process.
    """
    return Settings()


settings = get_settings()

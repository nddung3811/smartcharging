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

    openai_api_key: SecretStr = Field(validation_alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", min_length=1)
    openai_temperature: float = Field(default=0, ge=0, le=2)

    database_url: str

    mapbox_api_key: SecretStr = Field(validation_alias="MAPBOX_API_KEY")
    mapbox_api_base_url: str = "https://api.mapbox.com"
    routing_timeout_seconds: float = Field(default=5.0, gt=0, le=30)

    overload_trigger_ratio: float = Field(default=0.90, gt=0, le=1.5)
    overload_safe_ratio: float = Field(default=0.85, gt=0, le=1.0)
    overload_debounce_ticks: int = Field(default=3, ge=1, le=20)
    overload_telemetry_max_age_seconds: int = Field(default=120, ge=5, le=3600)
    overload_min_power_kw: float = Field(default=10, gt=0, le=100)
    overload_approval_reminder_minutes: int = Field(default=10, ge=1, le=120)
    schedule_reminder_minutes: int = Field(default=15, ge=1, le=180)
    proposal_ttl_seconds: int = Field(default=180, ge=30, le=3600)

    # Bộ xếp lịch. "heuristic" giữ nguyên hành vi MVP. "milp" bật thêm cửa
    # kiểm nhận cấp trạm bằng bộ giải M3.1 trước khi heuristic chọn giờ rẻ.
    optimizer_engine: Literal["heuristic", "milp"] = Field(default="heuristic")
    # Khi bật, lịch chỉ được sinh nếu MILP chứng minh được trạm còn công suất.
    # Tắt (mặc định) thì MILP loại hết trạm sẽ rơi về heuristic như cũ.
    optimizer_milp_strict: bool = Field(default=False)
    optimizer_milp_time_limit_seconds: float = Field(default=5.0, gt=0, le=60)
    # Trần tổng thời gian cho cả lượt xếp lịch nhiều trạm, và trần kích thước
    # mô hình cho một trạm (số trụ * số segment). Chi phí dựng mô hình cvxpy
    # tăng siêu tuyến tính nên phải chặn cả hai, xem src/optimization/milp_bridge.py.
    optimizer_milp_total_budget_seconds: float = Field(default=10.0, gt=0, le=300)
    optimizer_milp_max_model_cells: int = Field(default=32, ge=1, le=4096)
    optimizer_milp_horizon_cap_minutes: int = Field(default=120, ge=15, le=1440)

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
    def reject_insecure_production_secret(self) -> "Settings":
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

"""Liveness and dependency-aware readiness endpoints."""

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from src.api.schemas.common import DependencyHealth, HealthResponse, ReadinessResponse
from src.product.persistence import database_from_url
from src.product.runtime_config import RuntimeConfig

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Return local application liveness without probing external systems."""

    return HealthResponse(status="ok")


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
)
def readiness(response: Response) -> ReadinessResponse:
    """Report boot-critical dependencies without leaking connection details."""

    config = RuntimeConfig.from_environment()
    dependencies: dict[str, DependencyHealth] = {}
    try:
        config.validate()
    except RuntimeError:
        dependencies["configuration"] = DependencyHealth(status="error", required=True)
    else:
        dependencies["configuration"] = DependencyHealth(status="ok", required=True)

    try:
        database = database_from_url(config.database_url, app_env=config.app_env)
        with database.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        database.engine.dispose()
        dependencies["database"] = DependencyHealth(status="ok", required=True)
    except Exception:
        dependencies["database"] = DependencyHealth(status="error", required=True)

    dependencies["routing"] = DependencyHealth(
        status="configured" if config.osrm_base_url else "error",
        required=config.app_env == "production",
    )
    dependencies["geocoder"] = DependencyHealth(
        status="configured" if config.geocoder_base_url else "disabled",
        required=config.app_env == "production",
    )
    llm_enabled = config.conversation_llm_enabled or config.explanation_llm_enabled
    dependencies["llm"] = DependencyHealth(
        status="configured" if llm_enabled else "disabled",
        required=False,
    )
    ready = all(item.status != "error" for item in dependencies.values() if item.required)
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="ready" if ready else "not_ready", dependencies=dependencies)

"""Liveness and dependency-aware readiness endpoints."""

from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode
from urllib.request import urlopen

from fastapi import APIRouter, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select, text

from src.api.schemas.common import DependencyHealth, HealthResponse, ReadinessResponse
from src.product.http_hardening import HTTP_METRICS
from src.product.persistence import database_from_url
from src.product.persistence.models import ServiceHeartbeatRow
from src.product.runtime_config import RuntimeConfig

router = APIRouter()


def _probe(url: str) -> str:
    if not url:
        return "disabled"
    try:
        with urlopen(url, timeout=1.5) as dependency_response:  # noqa: S310 -- deployment-controlled URL.
            return "ok" if 200 <= dependency_response.status < 400 else "error"
    except Exception:
        return "error"


def _heartbeat_status(database, service_kind: str, *, now: datetime | None = None) -> str:
    current = now or datetime.now(UTC)
    try:
        with database.transaction() as session:
            latest = session.scalar(
                select(func.max(ServiceHeartbeatRow.last_heartbeat_at)).where(
                    ServiceHeartbeatRow.service_kind == service_kind
                )
            )
        if latest is None:
            return "error"
        if latest.tzinfo is None:
            latest = latest.replace(tzinfo=UTC)
        return "ok" if latest >= current - timedelta(seconds=45) else "error"
    except Exception:
        return "error"


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Return local application liveness without probing external systems."""

    return HealthResponse(status="ok")


@router.get("/metrics", response_class=PlainTextResponse, include_in_schema=False)
def metrics() -> str:
    return HTTP_METRICS.render()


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

    database = None
    try:
        database = database_from_url(config.database_url, app_env=config.app_env)
        with database.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        dependencies["database"] = DependencyHealth(status="ok", required=True)
    except Exception:
        dependencies["database"] = DependencyHealth(status="error", required=True)

    production = config.app_env == "production"
    dependencies["worker"] = DependencyHealth(
        status=_heartbeat_status(database, "optimization_worker") if database else "error",
        required=production,
    )
    dependencies["scheduler"] = DependencyHealth(
        status=_heartbeat_status(database, "optimization_scheduler") if database else "error",
        required=production,
    )
    routing_probe = (
        f"{config.osrm_base_url}/route/v1/driving/105.8,21.0;105.81,21.01?overview=false"
        if config.osrm_base_url
        else ""
    )
    geocoder_probe = (
        f"{config.geocoder_base_url}/search?{urlencode({'q': 'Ha Noi', 'format': 'json', 'limit': 1})}"
        if config.geocoder_base_url
        else ""
    )
    dependencies["routing"] = DependencyHealth(
        status=_probe(routing_probe),
        required=config.app_env == "production",
    )
    dependencies["geocoder"] = DependencyHealth(
        status=_probe(geocoder_probe),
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
    if database is not None:
        database.engine.dispose()
    return ReadinessResponse(status="ready" if ready else "not_ready", dependencies=dependencies)

from fastapi import APIRouter, Response, status
from sqlalchemy.exc import SQLAlchemyError

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.schemas.health import (
    HealthResponse,
    ReadinessReason,
    ReadinessResponse,
    RootResponse,
)
from src.services.readiness import (
    ReadinessSnapshot,
    inspect_business_readiness,
    readiness_message,
)

router = APIRouter(
    tags=["System"],
)


@router.get(
    "/",
    response_model=RootResponse,
    status_code=status.HTTP_200_OK,
    summary="Application information",
    description=("Return basic information about the EV Charging Agent API."),
)
async def root() -> RootResponse:
    """Trả thông tin cơ bản của ứng dụng."""

    return RootResponse(
        name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        docs_url=settings.docs_url,
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="API health check",
    description=("Check whether the FastAPI process is running."),
)
async def health_check() -> HealthResponse:
    """Kiểm tra process FastAPI còn hoạt động."""

    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
    )


@router.get(
    "/readiness",
    response_model=ReadinessResponse,
    summary="Business readiness check",
    description=(
        "Report whether canonical operational data can serve the verified charging engine. "
        "This endpoint is not a container liveness probe."
    ),
)
async def readiness_check(response: Response) -> ReadinessResponse:
    """Return a structured reason without exposing database errors."""

    try:
        async with AsyncSessionLocal() as db:
            snapshot = await inspect_business_readiness(db)
    except SQLAlchemyError:
        snapshot = ReadinessSnapshot(ReadinessReason.DATABASE_UNAVAILABLE)
    if not snapshot.is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if snapshot.is_ready else "not_ready",
        reason_code=snapshot.reason_code,
        message=readiness_message(snapshot.reason_code),
        operational_station_count=snapshot.operational_station_count,
        connector_count=snapshot.connector_count,
        verified_supported_connector_count=(snapshot.verified_supported_connector_count),
    )

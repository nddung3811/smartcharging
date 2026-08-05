from fastapi import APIRouter, status

from src.core.config import settings
from src.models.schemas.health import (
    HealthResponse,
    RootResponse,
)

router = APIRouter(
    tags=["System"],
)


@router.get(
    "/",
    response_model=RootResponse,
    status_code=status.HTTP_200_OK,
    summary="Application information",
    description=(
        "Return basic information about the EV Charging Agent API."
    ),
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
    description=(
        "Check whether the FastAPI process is running."
    ),
)
async def health_check() -> HealthResponse:
    """Kiểm tra process FastAPI còn hoạt động."""

    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
    )

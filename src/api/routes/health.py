"""Health endpoint for the stateless P-036 product API."""

from fastapi import APIRouter

from src.api.schemas.common import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Return local application liveness without probing external systems."""

    return HealthResponse(status="ok")

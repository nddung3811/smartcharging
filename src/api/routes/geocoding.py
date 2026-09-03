from fastapi import APIRouter

from src.api.deps import CurrentUser
from src.schemas.geocoding import (
    GeocodedLocationResponse,
    GeocodingForwardRequest,
    GeocodingForwardResponse,
)
from src.services.geocoding import GeocodingService

router = APIRouter(prefix="/geocoding", tags=["Geocoding"])


@router.post("/forward", response_model=GeocodingForwardResponse)
async def forward_geocoding(
    payload: GeocodingForwardRequest,
    current_user: CurrentUser,
) -> GeocodingForwardResponse:
    del current_user
    proximity = (
        (payload.proximity_latitude, payload.proximity_longitude)
        if payload.proximity_latitude is not None
        else None
    )
    result = await GeocodingService().forward(
        payload.query,
        proximity=proximity,
        raise_on_provider_unavailable=True,
    )
    if result is None:
        return GeocodingForwardResponse(result=None)
    return GeocodingForwardResponse(
        result=GeocodedLocationResponse(
            latitude=result.latitude,
            longitude=result.longitude,
            label=result.display_name,
        )
    )

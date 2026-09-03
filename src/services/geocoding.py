from dataclasses import dataclass
from decimal import Decimal

import httpx

from src.core.config import settings
from src.services.base import VerificationUnresolvedError


@dataclass(frozen=True)
class GeocodedLocation:
    latitude: Decimal
    longitude: Decimal
    display_name: str
    source: str = "mapbox_geocoding"


class GeocodingProviderUnavailableError(VerificationUnresolvedError):
    code = "geocoding_provider_unavailable"


class GeocodingService:
    """Resolve a user-supplied place into a coordinate for confirmation."""

    async def forward(
        self,
        query: str,
        proximity: tuple[Decimal, Decimal] | None = None,
        *,
        raise_on_provider_unavailable: bool = False,
    ) -> GeocodedLocation | None:
        normalized = " ".join(query.split()).strip()
        if len(normalized) < 3:
            return None
        url = f"{settings.mapbox_api_base_url.rstrip('/')}/search/geocode/v6/forward"
        try:
            async with httpx.AsyncClient(
                timeout=settings.routing_timeout_seconds
            ) as client:
                response = await client.get(
                    url,
                    params={
                        "q": normalized,
                        "country": "vn",
                        "language": "vi",
                        "limit": 5,
                        **(
                            {"proximity": f"{proximity[1]},{proximity[0]}"}
                            if proximity is not None
                            else {}
                        ),
                        "access_token": settings.mapbox_api_key.get_secret_value(),
                    },
                )
                response.raise_for_status()
                features = response.json().get("features", [])
                if not features:
                    return None
                feature = max(
                    features,
                    key=lambda item: float((item.get("properties") or {}).get("match_code", {}).get("confidence") == "exact")
                    + float(item.get("relevance") or 0),
                )
                coordinates = feature["geometry"]["coordinates"]
                properties = feature.get("properties") or {}
                name = (
                    properties.get("full_address")
                    or feature.get("place_name")
                    or properties.get("name")
                    or normalized
                )
                return GeocodedLocation(
                    latitude=Decimal(str(coordinates[1])),
                    longitude=Decimal(str(coordinates[0])),
                    display_name=str(name),
                )
        except httpx.HTTPError as exc:
            if raise_on_provider_unavailable:
                raise GeocodingProviderUnavailableError(
                    "Dịch vụ tìm địa chỉ tạm thời không khả dụng. Hãy thử lại hoặc dùng vị trí hiện tại.",
                    detail_code="geocoding_provider_unavailable",
                ) from exc
            return None
        except (IndexError, KeyError, TypeError, ValueError):
            return None


__all__ = [
    "GeocodedLocation",
    "GeocodingProviderUnavailableError",
    "GeocodingService",
]

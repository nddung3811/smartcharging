from decimal import Decimal

from pydantic import BaseModel, Field, model_validator


class GeocodingForwardRequest(BaseModel):
    query: str = Field(min_length=3, max_length=300)
    proximity_latitude: Decimal | None = None
    proximity_longitude: Decimal | None = None

    @model_validator(mode="after")
    def validate_proximity(self) -> "GeocodingForwardRequest":
        if (self.proximity_latitude is None) != (self.proximity_longitude is None):
            raise ValueError("proximity latitude and longitude must be supplied together")
        return self


class GeocodedLocationResponse(BaseModel):
    latitude: Decimal
    longitude: Decimal
    label: str


class GeocodingForwardResponse(BaseModel):
    result: GeocodedLocationResponse | None

"""Database spatial expressions that do not require PostGIS."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.sql.elements import ColumnElement

EARTH_RADIUS_KM = 6371.0088
KM_PER_LATITUDE_DEGREE = 111.32


@dataclass(frozen=True, slots=True)
class BoundingBox:
    min_longitude: Decimal
    min_latitude: Decimal
    max_longitude: Decimal
    max_latitude: Decimal


def radius_bounding_box(
    latitude: Decimal,
    longitude: Decimal,
    radius_km: Decimal,
) -> BoundingBox:
    latitude_delta = float(radius_km) / KM_PER_LATITUDE_DEGREE
    longitude_scale = max(0.01, math.cos(math.radians(float(latitude))))
    longitude_delta = min(180.0, float(radius_km) / (KM_PER_LATITUDE_DEGREE * longitude_scale))
    return BoundingBox(
        Decimal(str(max(-180.0, float(longitude) - longitude_delta))),
        Decimal(str(max(-90.0, float(latitude) - latitude_delta))),
        Decimal(str(min(180.0, float(longitude) + longitude_delta))),
        Decimal(str(min(90.0, float(latitude) + latitude_delta))),
    )


def haversine_km_expression(
    latitude_column: Any,
    longitude_column: Any,
    latitude: Decimal,
    longitude: Decimal,
) -> ColumnElement[float]:
    latitude_delta = func.radians(latitude_column - latitude)
    longitude_delta = func.radians(longitude_column - longitude)
    value = func.power(func.sin(latitude_delta / 2), 2) + func.cos(func.radians(latitude)) * func.cos(
        func.radians(latitude_column)
    ) * func.power(func.sin(longitude_delta / 2), 2)
    return EARTH_RADIUS_KM * 2 * func.asin(func.sqrt(func.least(1.0, value)))

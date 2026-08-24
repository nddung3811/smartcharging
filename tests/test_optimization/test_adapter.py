import uuid
from decimal import Decimal
from types import SimpleNamespace

from src.optimization.adapter import _station_ids_within_radius


def test_station_radius_is_hard_limit_on_routed_distance() -> None:
    inside = uuid.uuid4()
    boundary = uuid.uuid4()
    outside = uuid.uuid4()

    result = _station_ids_within_radius(
        {
            inside: SimpleNamespace(distance_km=Decimal("4.2")),
            boundary: SimpleNamespace(distance_km=Decimal("10")),
            outside: SimpleNamespace(distance_km=Decimal("10.01")),
        },
        Decimal("10"),
    )

    assert result == {inside, boundary}

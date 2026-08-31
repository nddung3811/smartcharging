import uuid

import pytest
from pydantic import ValidationError

from src.schemas.vehicle import VehicleCreate


def test_vehicle_create_requires_and_normalizes_vietnamese_license_plate() -> None:
    payload = VehicleCreate(vehicle_model_id=uuid.uuid4(), license_plate="30a-123.45")

    assert payload.license_plate == "30A-123.45"


@pytest.mark.parametrize("license_plate", [None, "", "30A12345", "ABC-123.45"])
def test_vehicle_create_rejects_missing_or_invalid_license_plate(license_plate: str | None) -> None:
    with pytest.raises(ValidationError):
        VehicleCreate(vehicle_model_id=uuid.uuid4(), license_plate=license_plate)

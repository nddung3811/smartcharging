from decimal import Decimal

from src.agents.vehicle_range import catalog_max_range_km, estimate_vehicle_range


def _vehicle(name: str) -> dict:
    return {
        "vehicle_model": {"display_name": name},
        "battery_capacity_kwh": "60",
        "energy_consumption_kwh_per_100_km": "15",
    }


def test_catalog_range_combines_display_name_and_separate_variant() -> None:
    vehicle = _vehicle("VF 8")
    vehicle["vehicle_model"]["variant"] = "Eco"
    vehicle["vehicle_model"]["code"] = "VINFAST_VF8_ECO"
    assert catalog_max_range_km(vehicle) == Decimal("562")


def test_vinfast_variant_uses_most_specific_catalog_range() -> None:
    assert catalog_max_range_km(_vehicle("VinFast VF 8 Eco")) == Decimal("562")
    assert catalog_max_range_km(_vehicle("VinFast VF8 Plus")) == Decimal("457")
    assert catalog_max_range_km(_vehicle("VF 8 The All-New")) == Decimal("480")


def test_range_estimate_keeps_five_percent_reserve() -> None:
    result = estimate_vehicle_range(_vehicle("VinFast VF 9 Eco"), 10)
    assert result["max_range_km"] == Decimal("626")
    assert result["estimated_range_km"] == Decimal("31.3")
    assert result["km_per_percent"] == Decimal("6.26")


def test_unknown_model_falls_back_to_energy_consumption() -> None:
    result = estimate_vehicle_range(_vehicle("Unknown EV"), 55)
    assert result["source"] == "vehicle_energy_consumption"
    assert result["max_range_km"] == Decimal("400")
    assert result["estimated_range_km"] == Decimal("200")

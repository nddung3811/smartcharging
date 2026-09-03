"""Deterministic EV range estimates used by conversational read capabilities."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from typing import Any, Mapping

MINIMUM_ARRIVAL_RESERVE_PERCENT = Decimal("5")

# Manufacturer-published/curated maximum range supplied for this application.
VINFAST_MAX_RANGE_KM: dict[str, Decimal] = {
    "vf2": Decimal("210"),
    "vf3": Decimal("210"),
    "vf5": Decimal("326"),
    "vf6": Decimal("381"),
    "vf7 eco": Decimal("375"),
    "vf7 plus": Decimal("431"),
    "vf8 eco": Decimal("562"),
    "vf8 plus": Decimal("457"),
    "vf8 the all new": Decimal("480"),
    "vf9 eco": Decimal("626"),
    "vf9 plus": Decimal("602"),
    "vf mpv 7": Decimal("450"),
    "herio green": Decimal("326"),
    "limo green": Decimal("450"),
    "minio green": Decimal("210"),
    "nerio green": Decimal("318"),
}


def _normalize(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char)).casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = " ".join(text.split())
    return re.sub(r"\bvf\s+(\d)", r"vf\1", text)


def vehicle_model_name(vehicle: Mapping[str, Any]) -> str:
    model = vehicle.get("vehicle_model")
    if isinstance(model, Mapping):
        return " ".join(
            str(value) for value in (model.get("display_name"), model.get("variant"), model.get("code")) if value
        )
    return str(vehicle.get("vehicle_model_name") or vehicle.get("name") or "")


def catalog_max_range_km(vehicle: Mapping[str, Any]) -> Decimal | None:
    name = _normalize(vehicle_model_name(vehicle))
    matches = [(key, value) for key, value in VINFAST_MAX_RANGE_KM.items() if key in name]
    return max(matches, key=lambda item: len(item[0]))[1] if matches else None


def estimate_vehicle_range(
    vehicle: Mapping[str, Any], current_soc: object, *, reserve_percent: Decimal = MINIMUM_ARRIVAL_RESERVE_PERCENT
) -> dict[str, Decimal | str]:
    soc = Decimal(str(current_soc))
    usable_percent = max(Decimal("0"), soc - reserve_percent)
    maximum = catalog_max_range_km(vehicle)
    if maximum is not None:
        return {
            "estimated_range_km": maximum * usable_percent / Decimal("100"),
            "max_range_km": maximum,
            "km_per_percent": maximum / Decimal("100"),
            "percent_per_km": Decimal("100") / maximum,
            "reserve_percent": reserve_percent,
            "source": "vinfast_max_range_catalog",
        }
    battery = Decimal(str(vehicle["battery_capacity_kwh"]))
    consumption = Decimal(str(vehicle["energy_consumption_kwh_per_100_km"]))
    maximum = battery / consumption * Decimal("100")
    return {
        "estimated_range_km": maximum * usable_percent / Decimal("100"),
        "max_range_km": maximum,
        "km_per_percent": maximum / Decimal("100"),
        "percent_per_km": Decimal("100") / maximum,
        "reserve_percent": reserve_percent,
        "source": "vehicle_energy_consumption",
    }


__all__ = ["MINIMUM_ARRIVAL_RESERVE_PERCENT", "VINFAST_MAX_RANGE_KM", "estimate_vehicle_range"]

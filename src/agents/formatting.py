"""Pure presentation helpers shared by response nodes."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from src.core.timezone import ensure_app_timezone


def vehicle_label(item: Mapping[str, Any]) -> str:
    model = item.get("vehicle_model")
    if isinstance(model, Mapping) and model.get("display_name"):
        return str(model["display_name"])
    return str(item.get("vehicle_model_name") or item.get("vehicle_name") or item.get("name") or "Xe điện")


def public_equipment_label(value: Any, fallback: str = "trụ sạc") -> str:
    label = re.sub(r"\s*#\s*\d+\b", "", str(value or fallback)).strip()
    return label or fallback


def display_schedule_time(value: Any) -> str:
    if not value:
        return "chưa xác định"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    return ensure_app_timezone(parsed).strftime("%H:%M %d/%m/%Y")


def display_money(value: Any) -> str:
    if value is None:
        return "0"
    try:
        return f"{Decimal(str(value)):,.0f}".replace(",", ".")
    except (ValueError, TypeError, ArithmeticError):
        return str(value)


def display_number(value: Any, *, max_decimal_places: int = 2) -> str:
    """Format a user-facing decimal without leaking backend precision."""

    if value is None:
        return ""
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            return str(value)
        quantum = Decimal("1").scaleb(-max_decimal_places)
        rounded = number.quantize(quantum, rounding=ROUND_HALF_UP)
        rendered = format(rounded, "f").rstrip("0").rstrip(".")
        return "0" if rendered in {"", "-0"} else rendered
    except (InvalidOperation, ValueError, TypeError, ArithmeticError):
        return str(value)


__all__ = [
    "display_money",
    "display_number",
    "display_schedule_time",
    "public_equipment_label",
    "vehicle_label",
]

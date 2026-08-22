from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from src.db.models.pricing import DEFAULT_IDLE_FEE_TIERS
from src.models.schemas.vehicle import VehicleCreate
from src.services.billing import BillingService, billable_minutes, idle_fee_vnd
from src.services.charging_session import (
    activation_planned_power,
    due_session_planned_power,
    estimate_full_charge_progress,
    scheduled_session_power,
)
from src.services.routing import haversine_km


def test_idle_fee_boundaries_use_started_minute_rounding() -> None:
    assert idle_fee_vnd(10, DEFAULT_IDLE_FEE_TIERS) == 0
    assert idle_fee_vnd(11, DEFAULT_IDLE_FEE_TIERS) == 1_000
    assert idle_fee_vnd(60, DEFAULT_IDLE_FEE_TIERS) == 50_000
    assert idle_fee_vnd(61, DEFAULT_IDLE_FEE_TIERS) == 52_000
    assert idle_fee_vnd(120, DEFAULT_IDLE_FEE_TIERS) == 170_000
    assert idle_fee_vnd(121, DEFAULT_IDLE_FEE_TIERS) == 174_000


def test_billable_minutes_starts_after_ten_exact_minutes() -> None:
    completed = datetime(2026, 8, 13, tzinfo=timezone.utc)
    assert billable_minutes(completed, completed + timedelta(minutes=10)) == 10
    assert billable_minutes(completed, completed + timedelta(minutes=10, seconds=1)) == 11


def test_total_uses_fixed_vnd_energy_rate_and_idle_fee() -> None:
    completed = datetime(2026, 8, 13, tzinfo=timezone.utc)
    session = SimpleNamespace(
        delivered_energy_kwh=Decimal("14.2"),
        current_soc=Decimal("100"),
        charging_completed_at=completed,
        pricing_snapshot={
            "energy_rate_vnd_per_kwh": "3858",
            "idle_fee_tiers": DEFAULT_IDLE_FEE_TIERS,
        },
    )
    energy, idle, total = BillingService.calculate(
        session, completed + timedelta(minutes=11)
    )
    assert energy == Decimal("54784")
    assert idle == Decimal("1000")
    assert total == Decimal("55784")


def test_idle_fee_does_not_start_at_requested_target_below_full_charge() -> None:
    completed = datetime(2026, 8, 13, tzinfo=timezone.utc)
    session = SimpleNamespace(
        delivered_energy_kwh=Decimal("10"),
        current_soc=Decimal("80"),
        charging_completed_at=completed,
        pricing_snapshot={
            "energy_rate_vnd_per_kwh": "3858",
            "idle_fee_tiers": DEFAULT_IDLE_FEE_TIERS,
        },
    )

    _, idle, _ = BillingService.calculate(
        session, completed + timedelta(hours=3)
    )

    assert idle == Decimal("0")


def test_ac_11_kw_session_never_charges_idle_fee() -> None:
    completed = datetime(2026, 8, 20, tzinfo=timezone.utc)
    session = SimpleNamespace(
        delivered_energy_kwh=Decimal("20"),
        current_soc=Decimal("100"),
        charging_completed_at=completed,
        pricing_snapshot={
            "energy_rate_vnd_per_kwh": "3858",
            "idle_fee_tiers": DEFAULT_IDLE_FEE_TIERS,
            "idle_fee_enabled": False,
        },
    )

    energy, idle, total = BillingService.calculate(
        session, completed + timedelta(days=1)
    )

    assert energy == Decimal("77160")
    assert idle == Decimal("0")
    assert total == energy


def test_estimated_charging_continues_beyond_requested_target() -> None:
    new_soc, accepted_grid = estimate_full_charge_progress(
        current_soc=Decimal("80"),
        delta_grid_kwh=Decimal("6"),
        battery_capacity_kwh=Decimal("60"),
        charging_efficiency=Decimal("1"),
    )

    assert new_soc == Decimal("90")
    assert accepted_grid == Decimal("6")


def test_estimated_charging_stops_only_at_full_battery() -> None:
    new_soc, accepted_grid = estimate_full_charge_progress(
        current_soc=Decimal("99"),
        delta_grid_kwh=Decimal("10"),
        battery_capacity_kwh=Decimal("60"),
        charging_efficiency=Decimal("1"),
    )

    assert new_soc == Decimal("100")
    assert accepted_grid == Decimal("0.6")


def test_scheduled_session_resumes_after_target_window_instead_of_stalling() -> None:
    planned_end = datetime(2026, 8, 13, tzinfo=timezone.utc)

    power = scheduled_session_power(
        capacity=Decimal("60"),
        requested_power=Decimal("0"),
        scheduled_power=Decimal("0"),
        current_soc=Decimal("79.99"),
        target_soc=Decimal("80"),
        measured_at=planned_end,
        planned_end_time=planned_end,
    )

    assert power == Decimal("60")


def test_scheduled_session_keeps_power_after_target_is_reached() -> None:
    planned_end = datetime(2026, 8, 13, tzinfo=timezone.utc)

    power = scheduled_session_power(
        capacity=Decimal("60"),
        requested_power=Decimal("45"),
        scheduled_power=Decimal("0"),
        current_soc=Decimal("80"),
        target_soc=Decimal("80"),
        measured_at=planned_end - timedelta(minutes=10),
        planned_end_time=planned_end,
    )

    assert power == Decimal("45")


def test_due_session_uses_catch_up_power_after_missed_window() -> None:
    start = datetime(2026, 8, 14, 5, 30, tzinfo=timezone.utc)
    schedule = SimpleNamespace(
        planned_end_time=start + timedelta(minutes=30),
        slots=[
            SimpleNamespace(
                start_time=start,
                end_time=start + timedelta(minutes=15),
                planned_power_kw=Decimal("22"),
            ),
            SimpleNamespace(
                start_time=start + timedelta(minutes=15),
                end_time=start + timedelta(minutes=30),
                planned_power_kw=Decimal("40"),
            ),
        ],
    )

    assert due_session_planned_power(
        schedule, start + timedelta(hours=2)
    ) == Decimal("40")


def test_future_schedule_has_no_due_power_until_resident_physically_plugs() -> None:
    start = datetime(2026, 8, 16, 12, 0, tzinfo=timezone.utc)
    schedule = SimpleNamespace(
        planned_end_time=start + timedelta(hours=1),
        slots=[
            SimpleNamespace(
                start_time=start,
                end_time=start + timedelta(hours=1),
                planned_power_kw=Decimal("80"),
            )
        ],
    )

    assert due_session_planned_power(
        schedule, start - timedelta(minutes=30)
    ) == Decimal("0")
    assert activation_planned_power(
        schedule, start - timedelta(minutes=30), force_start=True
    ) == Decimal("80")


def test_resident_cannot_submit_vehicle_technical_fields() -> None:
    with pytest.raises(ValidationError):
        VehicleCreate.model_validate(
            {
                "vehicle_model_id": "00000000-0000-4000-8000-000000000100",
                "license_plate": "30A-12345",
                "battery_capacity_kwh": 60,
            }
        )


@pytest.mark.parametrize(
    "removed_field",
    ["name", "color", "note", "default_target_soc"],
)
def test_vehicle_cosmetic_fields_are_no_longer_accepted(removed_field: str) -> None:
    with pytest.raises(ValidationError):
        VehicleCreate.model_validate(
            {
                "vehicle_model_id": "00000000-0000-4000-8000-000000000100",
                "license_plate": "30A-12345",
                removed_field: "legacy value",
            }
        )


def test_haversine_distance_is_zero_for_same_point() -> None:
    assert haversine_km(
        Decimal("21.028511"),
        Decimal("105.804817"),
        Decimal("21.028511"),
        Decimal("105.804817"),
    ) == 0

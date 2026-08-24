from decimal import Decimal

import pytest

from src.verified_charging.economics import EconomicInputProvenance, TariffSchedule, TariffWindow


@pytest.fixture
def flat_tariff() -> TariffSchedule:
    """Synthetic test signal only; it is not an operational tariff."""
    return TariffSchedule(
        "TEST_CURRENCY",
        (TariffWindow(0, 24 * 60, Decimal("0.20")),),
        EconomicInputProvenance.PURE_SYNTHETIC,
    )


@pytest.fixture
def time_of_use_tariff() -> TariffSchedule:
    """Synthetic boundary at minute 30 for deterministic test coverage."""
    return TariffSchedule(
        "TEST_CURRENCY",
        (
            TariffWindow(0, 30, Decimal("0.10")),
            TariffWindow(30, 24 * 60, Decimal("0.20")),
        ),
        EconomicInputProvenance.PURE_SYNTHETIC,
    )

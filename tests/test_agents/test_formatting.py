from decimal import Decimal

from src.agents.formatting import display_number


def test_display_number_hides_backend_precision_and_trailing_zeroes() -> None:
    assert display_number(Decimal("1.188333333333333333"), max_decimal_places=1) == "1.2"
    assert display_number("22.00") == "22"
    assert display_number("0.40") == "0.4"


def test_display_number_preserves_non_numeric_fallback() -> None:
    assert display_number("chưa xác định") == "chưa xác định"

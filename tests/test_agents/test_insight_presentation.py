from src.agents.nodes.insights import _strategy_comparison_message


def _strategy(code: str, *, offer_id: str = "offer-1", station: str = "Vinhomes Thăng Long") -> dict:
    return {
        "strategy": code,
        "offer_id": offer_id,
        "station_id": offer_id,
        "station_name": station,
        "travel_minutes": 3,
        "completion_at": "2026-08-31T02:44:00+07:00",
        "user_energy_fee": "180431",
    }


def test_strategy_message_collapses_one_offer_winning_every_strategy() -> None:
    message = _strategy_comparison_message(
        [
            _strategy("CANONICAL"),
            _strategy("SHORTEST_TRAVEL"),
            _strategy("EARLIEST_COMPLETION"),
            _strategy("LOWEST_USER_COST"),
        ]
    )

    assert message.count("Vinhomes Thăng Long") == 1
    assert "cân bằng tốt nhất, đi gần nhất, hoàn thành sớm nhất và chi phí thấp nhất" in message


def test_strategy_message_groups_different_winners() -> None:
    message = _strategy_comparison_message(
        [
            _strategy("CANONICAL"),
            _strategy("SHORTEST_TRAVEL"),
            _strategy("EARLIEST_COMPLETION", offer_id="offer-2", station="Nam An Khánh"),
            _strategy("LOWEST_USER_COST", offer_id="offer-2", station="Nam An Khánh"),
        ]
    )

    assert message.count("Vinhomes Thăng Long") == 1
    assert message.count("Nam An Khánh") == 1
    assert "Mỗi trạm nổi bật" in message

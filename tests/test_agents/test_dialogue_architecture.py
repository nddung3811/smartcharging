import uuid
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import HumanMessage

from src.agents.dialogue import clarification_update, public_missing_fields
from src.agents.nodes import charging_request, station_assistance
from src.agents.tools.station import (
    _rank_nearby_station_items,
    _station_similarity,
    _station_terms,
)


def test_create_idempotency_key_survives_adjacent_agent_turns(monkeypatch) -> None:
    fixed_now = datetime.fromisoformat("2026-08-27T10:03:00+07:00")
    monkeypatch.setattr(charging_request, "local_now", lambda: fixed_now)
    user_id = uuid.uuid4()
    vehicle_id = uuid.uuid4()
    data = {
        "vehicle_id": vehicle_id,
        "current_soc": 20,
        "target_soc": 80,
        "charge_immediately": True,
    }
    location = {"latitude": 21.0, "longitude": 105.8}

    first = charging_request._create_request_idempotency_key(
        {"agent_turn_key": "turn-one"},  # type: ignore[arg-type]
        user_id,
        data,
        location,
    )
    second = charging_request._create_request_idempotency_key(
        {"agent_turn_key": "turn-two"},  # type: ignore[arg-type]
        user_id,
        data,
        location,
    )

    assert first == second
    assert len(first) <= 100


def test_station_ranking_uses_only_one_consistent_distance_basis() -> None:
    geographically_nearest = {
        "id": "geo",
        "straight_line_distance_km": "0.2",
        "route_distance_km": "0.7",
        "route_source": "mapbox_driving",
        "available_connectors": 2,
    }
    driving_nearest = {
        "id": "road",
        "straight_line_distance_km": "0.3",
        "route_distance_km": "0.6",
        "route_source": "mapbox_driving",
        "available_connectors": 2,
    }

    ranked, basis = _rank_nearby_station_items([geographically_nearest, driving_nearest])
    assert basis == "driving"
    assert [item["id"] for item in ranked] == ["road", "geo"]

    geographically_nearest["route_source"] = "straight_line_estimate"
    ranked, basis = _rank_nearby_station_items([geographically_nearest, driving_nearest])
    assert basis == "straight_line"
    assert [item["id"] for item in ranked] == ["geo", "road"]


def test_clarification_counts_failed_answers_not_initial_question() -> None:
    initial = clarification_update({}, ["target_soc"], "Mục tiêu?")
    assert initial["clarification_attempts"]["target_soc"] == 0
    failed = clarification_update(
        {
            **initial,
            "dialogue_frame": initial["dialogue_frame"],
        },
        ["target_soc"],
        "Mục tiêu?",
    )
    assert failed["clarification_attempts"]["target_soc"] == 1


def test_public_missing_fields_is_gated_and_whitelisted_in_frame_order() -> None:
    assert public_missing_fields(
        {
            "next_action": "wait_for_user",
            "dialogue_frame": {
                "awaiting": "charging_fields",
                "expected_fields": [
                    "target_soc",
                    "station_query",
                    "vehicle_id",
                    "current_soc",
                ],
            }
        }
    ) == ["target_soc", "vehicle_id", "current_soc"]
    assert public_missing_fields(
        {
            "next_action": "end",
            "dialogue_frame": {
                "awaiting": "charging_fields",
                "expected_fields": ["target_soc", "vehicle_id"],
            },
        }
    ) == []
    assert public_missing_fields(
        {
            "next_action": "wait_for_user",
            "dialogue_frame": {
                "awaiting": "station_selection",
                "expected_fields": ["vehicle_id"],
            }
        }
    ) == []


def test_station_matching_removes_domain_stop_words_and_tolerates_typo() -> None:
    assert _station_terms("sạc tại trạm Vinhomes Thăng Long") == ("vinhomes", "thang", "long")
    assert _station_similarity("vinhome thang long", "Vinhomes Thăng Long") > 0.9


@pytest.mark.asyncio
async def test_station_assistance_filters_connector_and_explains_estimate(monkeypatch) -> None:
    vehicle_id = uuid.uuid4()
    station_id = uuid.uuid4()
    monkeypatch.setattr(
        station_assistance,
        "list_user_vehicles",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": [
                        {
                            "id": str(vehicle_id),
                            "connector_type": "CCS2",
                            "battery_capacity_kwh": "60",
                            "energy_consumption_kwh_per_100_km": "14.5",
                        }
                    ],
                }
            )
        ),
    )
    monkeypatch.setattr(
        station_assistance,
        "find_nearby_charging_stations",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": {
                        "stations": [
                            {
                                "id": str(station_id),
                                "name": "OCP3",
                                "code": "OCP3",
                                "route_distance_km": "2.0",
                                "straight_line_distance_km": "1.5",
                                "route_duration_minutes": "5",
                                "chargers": [{"connectors": [{"connector_type": "CCS2", "status": "available"}]}],
                            }
                        ]
                    },
                }
            )
        ),
    )
    result = await station_assistance.station_assistance_node(
        {
            "user_id": uuid.uuid4(),
            "selected_vehicle_id": vehicle_id,
            "current_location": {"latitude": 20.0, "longitude": 105.0},
            "extracted_data": {"current_soc": 10},
            "messages": [HumanMessage(content="10% có đi được đến trạm gần nhất không")],
        },
        {"configurable": {"db": object()}},
    )
    assert result["map_station_focus_id"] == str(station_id)
    assert "xe có đủ pin để tới trạm" in result["messages"][0].content.casefold()
    assert "dùng khoảng 0.48% pin" in result["messages"][0].content
    assert "còn khoảng 9.52%" in result["messages"][0].content
    assert "khoảng 5 phút" in result["messages"][0].content


@pytest.mark.asyncio
async def test_station_assistance_asks_user_to_choose_vehicle(monkeypatch) -> None:
    monkeypatch.setattr(
        station_assistance,
        "list_user_vehicles",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": [
                        {
                            "id": str(uuid.uuid4()),
                            "vehicle_model": {"display_name": "VF 8 Eco"},
                            "license_plate": "30A-1",
                        },
                        {
                            "id": str(uuid.uuid4()),
                            "vehicle_model": {"display_name": "VF 9 Plus"},
                            "license_plate": "30A-2",
                        },
                    ],
                }
            )
        ),
    )
    result = await station_assistance.station_assistance_node(
        {
            "user_id": uuid.uuid4(),
            "current_location": {"latitude": 20.0, "longitude": 105.0},
            "extracted_data": {"current_soc": 10},
        },
        {"configurable": {"db": object()}},
    )
    assert result["next_action"] == "wait_for_user"
    assert result["missing_fields"] == ["vehicle_ordinal"]
    assert "VF 8 Eco" in result["messages"][0].content


def test_repeated_clarification_does_not_demand_an_example_format() -> None:
    result = clarification_update(
        {
            "active_capability": "create_charging_request",
            "clarification_attempts": {"departure_time": 1},
            "dialogue_frame": {"expected_fields": ["departure_time"]},
        },  # type: ignore[arg-type]
        ["departure_time"],
        "Bạn muốn lấy xe lúc nào?",
    )

    assert "đúng định dạng" not in result["message"]
    assert result["message"] == "Bạn muốn lấy xe lúc nào?"

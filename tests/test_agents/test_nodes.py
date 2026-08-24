import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.agents import nodes


@pytest.mark.asyncio
async def test_classification_preserves_pending_charging_request(monkeypatch) -> None:
    structured = AsyncMock(return_value=nodes.IntentClassification(intent="unknown"))
    monkeypatch.setattr(nodes, "_structured", structured)

    result = await nodes.classify_intent_node(
        {
            "messages": [nodes.HumanMessage(content="36%")],
            "missing_fields": ["current_soc"],
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "create_charging_request"
    assert result["error_code"] is None
    structured.assert_awaited_once()


@pytest.mark.asyncio
async def test_explicit_schedule_intent_clears_pending_request_state(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.IntentClassification(intent="view_charging_schedule")),
    )

    result = await nodes.classify_intent_node(
        {
            "messages": [nodes.HumanMessage(content="Xem lịch sạc của tôi")],
            "missing_fields": ["current_soc"],
            "extracted_data": {"target_soc": 90},
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "view_charging_schedule"
    assert result["missing_fields"] == []
    assert result["extracted_data"] == {}


@pytest.mark.asyncio
async def test_charge_with_soc_range_forces_create_when_llm_says_update(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.IntentClassification(
                intent="update_charging_request"
            )
        ),
    )

    result = await nodes.classify_intent_node(
        {
            "messages": [
                nodes.HumanMessage(content="sạc xe từ 10 lên 100%")
            ],
        }
    )

    assert result["intent"] == "create_charging_request"


@pytest.mark.asyncio
async def test_explicit_new_charge_clears_pending_charge_vehicle_and_soc(
    monkeypatch,
) -> None:
    old_vehicle_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.IntentClassification(
                intent="create_charging_request"
            )
        ),
    )

    result = await nodes.classify_intent_node(
        {
            "intent": "create_charging_request",
            "messages": [nodes.HumanMessage(content="sạc xe ngay")],
            "vehicle_id": old_vehicle_id,
            "vehicle_options": [{"id": str(old_vehicle_id)}],
            "extracted_data": {
                "vehicle_id": old_vehicle_id,
                "current_soc": 80,
            },
            "missing_fields": ["target_soc"],
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "create_charging_request"
    assert result["vehicle_id"] is None
    assert result["vehicle_options"] == []
    assert result["extracted_data"] == {}
    assert result["missing_fields"] == []


@pytest.mark.asyncio
async def test_charge_extraction_reads_only_latest_user_message(monkeypatch) -> None:
    structured = AsyncMock(
        return_value=nodes.ChargingRequestExtraction(
            current_soc=50,
            target_soc=70,
        )
    )
    monkeypatch.setattr(nodes, "_structured", structured)

    result = await nodes.extract_charging_request_node(
        {
            "messages": [
                nodes.HumanMessage(content="sạc từ 80 lên 90"),
                nodes.AIMessage(content="Bạn muốn tạo yêu cầu khác không?"),
                nodes.HumanMessage(content="sạc từ 50-70"),
            ],
            "extracted_data": {"charge_immediately": True},
        }
    )

    extraction_state = structured.await_args.args[0]
    assert len(extraction_state["messages"]) == 1
    assert extraction_state["messages"][0].content == "sạc từ 50-70"
    assert result["extracted_data"] == {
        "charge_immediately": True,
        "current_soc": 50,
        "target_soc": 70,
    }


@pytest.mark.asyncio
async def test_explicit_soc_range_overrides_stale_or_incomplete_extraction(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.ChargingRequestExtraction(target_soc=70)
        ),
    )

    result = await nodes.extract_charging_request_node(
        {
            "messages": [nodes.HumanMessage(content="sạc từ 50-70")],
            "extracted_data": {"current_soc": 80},
        }
    )

    assert result["extracted_data"]["current_soc"] == 50
    assert result["extracted_data"]["target_soc"] == 70


@pytest.mark.asyncio
async def test_current_and_target_wording_is_parsed_deterministically(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.ChargingRequestExtraction()),
    )

    result = await nodes.extract_charging_request_node(
        {
            "messages": [nodes.HumanMessage(content="còn 10, mục tiêu 90")],
            "missing_fields": ["current_soc", "target_soc", "charging_preference"],
            "extracted_data": {},
        }
    )

    assert result["extracted_data"]["current_soc"] == 10
    assert result["extracted_data"]["target_soc"] == 90


@pytest.mark.asyncio
async def test_soc_pair_preserves_pending_create_intent(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.IntentClassification(
                intent="update_charging_request"
            )
        ),
    )

    result = await nodes.classify_intent_node(
        {
            "intent": "create_charging_request",
            "messages": [nodes.HumanMessage(content="sạc từ 80 lên 50")],
            "vehicle_id": uuid.uuid4(),
            "extracted_data": {"charge_immediately": True},
            "missing_fields": ["current_soc", "target_soc"],
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "create_charging_request"
    assert "extracted_data" not in result
    assert "vehicle_id" not in result


@pytest.mark.asyncio
async def test_bare_soc_pair_and_relative_deadline_preserve_pending_create_intent(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.IntentClassification(
                intent="update_charging_request"
            )
        ),
    )

    result = await nodes.classify_intent_node(
        {
            "intent": "create_charging_request",
            "messages": [nodes.HumanMessage(content="10-100, tối lấy")],
            "vehicle_id": uuid.uuid4(),
            "extracted_data": {},
            "missing_fields": [
                "current_soc",
                "target_soc",
                "charging_preference",
            ],
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "create_charging_request"
    assert "extracted_data" not in result
    assert nodes._explicit_soc_pair("10-100, tối lấy") == (10, 100)


@pytest.mark.asyncio
async def test_relative_pickup_time_keeps_selected_vehicle_create_flow(monkeypatch) -> None:
    selected_vehicle_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.IntentClassification(intent="update_charging_request")),
    )

    result = await nodes.classify_intent_node(
        {
            "intent": "create_charging_request",
            "messages": [nodes.HumanMessage(content="1 tiếng nữa lấy")],
            "vehicle_id": selected_vehicle_id,
            "selected_vehicle_id": selected_vehicle_id,
            "extracted_data": {"vehicle_id": selected_vehicle_id, "current_soc": 80, "target_soc": 100},
            "missing_fields": ["charging_preference"],
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "create_charging_request"
    assert "vehicle_id" not in result
    assert "extracted_data" not in result


@pytest.mark.asyncio
async def test_context_station_charge_preserves_station_and_forces_create(
    monkeypatch,
) -> None:
    station_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.IntentClassification(
                intent="get_station_realtime"
            )
        ),
    )

    result = await nodes.classify_intent_node(
        {
            "messages": [nodes.HumanMessage(content="sạc tại trạm này")],
            "selected_station_id": station_id,
            "preferred_station_id": station_id,
        }
    )

    assert result["intent"] == "create_charging_request"
    assert result["selected_station_id"] == station_id
    assert result["preferred_station_id"] == station_id


@pytest.mark.asyncio
async def test_context_station_query_is_not_resolved_as_literal_name(
    monkeypatch,
) -> None:
    station_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.ChargingRequestExtraction(
                station_query="trạm này"
            )
        ),
    )
    station_tool = AsyncMock(
        side_effect=AssertionError("must use the station stored in graph state")
    )
    monkeypatch.setattr(
        nodes,
        "get_realtime_station_information",
        SimpleNamespace(ainvoke=station_tool),
    )

    result = await nodes.extract_charging_request_node(
        {
            "messages": [nodes.HumanMessage(content="sạc tại trạm này")],
            "preferred_station_id": station_id,
            "extracted_data": {},
        }
    )

    assert result["selected_station_id"] == station_id
    assert result["preferred_station_id"] == station_id
    assert result["extracted_data"]["preferred_station_id"] == station_id
    station_tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_target_phrase_preserves_pending_create_intent(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.IntentClassification(
                intent="update_charging_request"
            )
        ),
    )

    result = await nodes.classify_intent_node(
        {
            "intent": "create_charging_request",
            "messages": [nodes.HumanMessage(content="sạc lên 50")],
            "vehicle_id": uuid.uuid4(),
            "extracted_data": {"current_soc": 90},
            "missing_fields": ["target_soc", "charging_preference"],
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "create_charging_request"
    assert "extracted_data" not in result
    assert "vehicle_id" not in result


@pytest.mark.asyncio
async def test_plain_soc_pair_does_not_imply_immediate_charging(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.ChargingRequestExtraction(
                current_soc=10,
                target_soc=100,
                charge_immediately=True,
            )
        ),
    )

    extracted_result = await nodes.extract_charging_request_node(
        {
            "messages": [nodes.HumanMessage(content="sạc từ 10 lên 100")],
            "missing_fields": [
                "current_soc",
                "target_soc",
                "charging_preference",
            ],
            "extracted_data": {},
        }
    )
    validated_result = await nodes.validate_required_data_node(
        {
            "vehicle_id": uuid.uuid4(),
            "extracted_data": extracted_result["extracted_data"],
        }
    )

    assert "charge_immediately" not in extracted_result["extracted_data"]
    assert "charging_preference" in validated_result["missing_fields"]
    assert validated_result["next_action"] == "ask_missing_information"


@pytest.mark.asyncio
async def test_single_soc_answer_fills_only_the_field_currently_missing(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.ChargingRequestExtraction(current_soc=50)
        ),
    )

    result = await nodes.extract_charging_request_node(
        {
            "messages": [nodes.HumanMessage(content="50")],
            "missing_fields": ["target_soc", "charging_preference"],
            "extracted_data": {"current_soc": 90},
        }
    )

    assert result["extracted_data"]["current_soc"] == 90
    assert result["extracted_data"]["target_soc"] == 50


@pytest.mark.asyncio
async def test_soc_answer_cannot_be_misrouted_as_sensitive_action(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.IntentClassification(intent="request_sensitive_action")),
    )

    result = await nodes.classify_intent_node(
        {
            "messages": [nodes.HumanMessage(content="10%")],
            "missing_fields": ["current_soc"],
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "create_charging_request"


@pytest.mark.asyncio
async def test_new_charge_with_optimal_station_is_create_not_reoptimize(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.IntentClassification(
                intent="optimize_charging_request"
            )
        ),
    )

    result = await nodes.classify_intent_node(
        {
            "messages": [
                nodes.HumanMessage(
                    content="Tôi cần sạc xe, tìm trụ sạc tối ưu nhất"
                )
            ]
        }
    )

    assert result["intent"] == "create_charging_request"


@pytest.mark.asyncio
async def test_nearby_station_phrase_overrides_ambiguous_classifier(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.IntentClassification(intent="general_question")),
    )

    result = await nodes.classify_intent_node(
        {"messages": [nodes.HumanMessage(content="Tìm trạm sạc quanh đây trong bán kính 5 km")]}
    )

    assert result["intent"] == "find_nearby_stations"


@pytest.mark.asyncio
async def test_station_status_phrase_overrides_general_question(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.IntentClassification(intent="general_question")),
    )

    result = await nodes.classify_intent_node(
        {"messages": [nodes.HumanMessage(content="Trạm Hồ Gươm còn trống bao nhiêu cổng?")]}
    )

    assert result["intent"] == "get_station_realtime"


@pytest.mark.asyncio
async def test_update_follow_up_preserves_pending_update_intent(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.IntentClassification(intent="unknown")),
    )

    result = await nodes.classify_intent_node(
        {
            "intent": "update_charging_request",
            "messages": [nodes.HumanMessage(content="2")],
            "missing_fields": ["charging_request_id"],
            "extracted_data": {"target_soc": 90},
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "update_charging_request"
    assert "extracted_data" not in result  # partial update preserves checkpoint data


@pytest.mark.asyncio
async def test_explicit_cancel_preempts_pending_update_selection(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.IntentClassification(intent="cancel_charging_request")
        ),
    )

    result = await nodes.classify_intent_node(
        {
            "intent": "update_charging_request",
            "messages": [nodes.HumanMessage(content="Thôi, hủy yêu cầu đó")],
            "missing_fields": ["charging_request_id"],
            "extracted_data": {"target_soc": 90},
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "cancel_charging_request"
    assert result["extracted_data"] == {}


@pytest.mark.asyncio
async def test_cancel_choice_follow_up_preserves_cancel_intent(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.IntentClassification(intent="unknown")),
    )

    result = await nodes.classify_intent_node(
        {
            "intent": "cancel_charging_request",
            "messages": [nodes.HumanMessage(content="1")],
            "missing_fields": ["charging_request_id"],
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "cancel_charging_request"


@pytest.mark.asyncio
async def test_optimize_choice_follow_up_preserves_optimize_intent(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.IntentClassification(intent="unknown")),
    )

    result = await nodes.classify_intent_node(
        {
            "intent": "optimize_charging_request",
            "messages": [nodes.HumanMessage(content="VF7")],
            "missing_fields": ["charging_request_id"],
            "next_action": "wait_for_user",
        }
    )

    assert result["intent"] == "optimize_charging_request"
    assert "missing_fields" not in result


@pytest.mark.asyncio
async def test_old_checkpoint_vehicle_reply_resumes_optimize(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.IntentClassification(intent="unknown")),
    )

    result = await nodes.classify_intent_node(
        {
            "messages": [
                nodes.AIMessage(
                    content="Hãy cho biết biển số hoặc mẫu xe cần tối ưu:\n1. VF 7 Plus"
                ),
                nodes.HumanMessage(content="29A-123.45"),
            ],
            "next_action": "end",
        }
    )

    assert result["intent"] == "optimize_charging_request"


@pytest.mark.asyncio
async def test_validation_asks_immediate_or_deadline_when_preference_is_missing() -> None:
    result = await nodes.validate_required_data_node(
        {
            "vehicle_id": uuid.uuid4(),
            "current_location": {"latitude": 21.0, "longitude": 105.8},
            "extracted_data": {
                "current_soc": 30,
                "target_soc": 80,
            },
        }
    )

    assert result["missing_fields"] == ["charging_preference"]


@pytest.mark.asyncio
async def test_validation_accepts_immediate_charging_without_deadline() -> None:
    result = await nodes.validate_required_data_node(
        {
            "vehicle_id": uuid.uuid4(),
            "current_location": {"latitude": 21.0, "longitude": 105.8},
            "extracted_data": {
                "current_soc": 30,
                "target_soc": 80,
                "charge_immediately": True,
            },
        }
    )

    assert result["missing_fields"] == []
    assert result["next_action"] == "create_charging_request"


@pytest.mark.asyncio
async def test_validation_rejects_target_not_above_current_soc() -> None:
    result = await nodes.validate_required_data_node(
        {
            "vehicle_id": uuid.uuid4(),
            "current_location": {"latitude": 21.0, "longitude": 105.8},
            "extracted_data": {
                "current_soc": 90,
                "target_soc": 80,
                "charge_immediately": True,
            },
        }
    )

    assert result["missing_fields"] == ["target_soc"]
    assert "target_soc" not in result["extracted_data"]
    assert "lớn hơn mức pin hiện tại 90%" in result["validation_message"]
    assert result["next_action"] == "ask_missing_information"


@pytest.mark.asyncio
async def test_get_schedule_propagates_request_id_for_follow_up_actions(
    monkeypatch,
) -> None:
    request_id = uuid.uuid4()
    schedule_id = uuid.uuid4()
    tool = AsyncMock(
        return_value={
            "ok": True,
            "data": {"id": str(schedule_id), "request_id": str(request_id)},
        }
    )
    monkeypatch.setattr(nodes, "get_charging_schedule", SimpleNamespace(ainvoke=tool))
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.ScheduleQueryExtraction(scope="current")),
    )
    db = object()

    result = await nodes.get_charging_schedule_node(
        {"user_id": uuid.uuid4()},
        {"configurable": {"db": db}},
    )

    assert result["charging_request_id"] == request_id
    assert result["charging_schedule_id"] == schedule_id
    assert result["next_action"] == "explain_schedule"


@pytest.mark.asyncio
async def test_cancel_active_request_requires_approval_before_stopping(
    monkeypatch,
) -> None:
    request_id = uuid.uuid4()
    session_id = uuid.uuid4()
    active_tool = AsyncMock(
        return_value={
            "ok": True,
            "data": [
                    {
                        "id": str(session_id),
                        "request_id": str(request_id),
                        "schedule_id": str(uuid.uuid4()),
                        "status": "charging",
                        "current_power_kw": "7.5",
                    }
            ],
        }
    )
    cancel_tool = AsyncMock()
    monkeypatch.setattr(nodes, "get_active_charging_session", SimpleNamespace(ainvoke=active_tool))
    monkeypatch.setattr(nodes, "cancel_charging_request", SimpleNamespace(ainvoke=cancel_tool))

    result = await nodes.cancel_charging_request_node(
        {"user_id": uuid.uuid4(), "charging_request_id": request_id},
        {"configurable": {"db": object()}},
    )

    assert result["next_action"] == "create_approval_request"
    assert result["pending_action"]["action_type"] == "stop_charging"
    assert result["pending_action"]["cancel_schedule"] is True
    assert result["pending_action"]["proposed_value"]["cancel_schedule"] is True
    cancel_tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancel_starting_reservation_does_not_require_approval(monkeypatch) -> None:
    request_id = uuid.uuid4()
    session_id = uuid.uuid4()
    cancel_tool = AsyncMock(
        return_value={"ok": True, "data": {"id": str(request_id), "status": "cancelled"}}
    )
    monkeypatch.setattr(
        nodes,
        "get_active_charging_session",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": [
                        {
                            "id": str(session_id),
                            "request_id": str(request_id),
                            "status": "starting",
                            "current_power_kw": "0",
                        }
                    ],
                }
            )
        ),
    )
    monkeypatch.setattr(
        nodes, "cancel_charging_request", SimpleNamespace(ainvoke=cancel_tool)
    )

    result = await nodes.cancel_charging_request_node(
        {"user_id": uuid.uuid4(), "charging_request_id": request_id},
        {"configurable": {"db": object()}},
    )

    assert result["next_action"] == "action_response"
    cancel_tool.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_schedule_can_return_history_without_stale_resource_ids(
    monkeypatch,
) -> None:
    tool = AsyncMock(return_value={"ok": True, "data": []})
    monkeypatch.setattr(nodes, "get_charging_schedule", SimpleNamespace(ainvoke=tool))
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.ScheduleQueryExtraction(scope="history")),
    )

    result = await nodes.get_charging_schedule_node(
        {
            "user_id": uuid.uuid4(),
            "charging_request_id": uuid.uuid4(),
            "charging_schedule_id": uuid.uuid4(),
        },
        {"configurable": {"db": object()}},
    )

    assert result["next_action"] == "explain_schedule"
    kwargs = tool.await_args.args[0]
    assert kwargs["include_history"] is True
    assert kwargs["charging_request_id"] is None
    assert kwargs["charging_schedule_id"] is None


@pytest.mark.asyncio
async def test_get_current_schedules_does_not_reuse_stale_resource_ids(monkeypatch) -> None:
    tool = AsyncMock(return_value={"ok": True, "data": []})
    monkeypatch.setattr(nodes, "get_charging_schedule", SimpleNamespace(ainvoke=tool))
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.ScheduleQueryExtraction(scope="current")),
    )

    result = await nodes.get_charging_schedule_node(
        {
            "user_id": uuid.uuid4(),
            "charging_request_id": uuid.uuid4(),
            "charging_schedule_id": uuid.uuid4(),
        },
        {"configurable": {"db": object()}},
    )

    kwargs = tool.await_args.args[0]
    assert kwargs["charging_request_id"] is None
    assert kwargs["charging_schedule_id"] is None
    assert result["next_action"] == "explain_schedule"


@pytest.mark.asyncio
async def test_find_nearby_stations_uses_profile_radius_and_returns_map_ids(monkeypatch) -> None:
    station_id = uuid.uuid4()
    tool = AsyncMock(
        return_value={
            "ok": True,
            "data": {
                "radius_km": "7",
                "stations": [
                    {
                        "id": str(station_id),
                        "name": "Trạm A",
                        "available_connectors": 2,
                        "total_connectors": 4,
                        "route_distance_km": "1.5",
                        "straight_line_distance_km": "1.2",
                        "route_duration_minutes": "6",
                    }
                ],
            },
        }
    )
    monkeypatch.setattr(nodes, "find_nearby_charging_stations", SimpleNamespace(ainvoke=tool))
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.NearbyStationQueryExtraction(radius_km=None)),
    )

    result = await nodes.find_nearby_stations_node(
        {
            "user_id": uuid.uuid4(),
            "current_location": {"latitude": 21.0, "longitude": 105.8},
            "max_search_radius_km": 7,
        },
        {"configurable": {"db": object()}},
    )

    assert result["map_station_ids"] == [str(station_id)]
    assert "2/4 cổng trống" in result["messages"][0].content
    assert result["messages"][0].content.startswith("Các trạm gần đây")
    assert "1.5 km, khoảng 6 phút" in result["messages"][0].content
    assert "bán kính" not in result["messages"][0].content
    assert tool.await_args.args[0]["radius_km"] == nodes.Decimal("7")


@pytest.mark.asyncio
async def test_find_nearby_stations_asks_for_typed_location_without_gps() -> None:
    result = await nodes.find_nearby_stations_node(
        {
            "messages": [nodes.HumanMessage(content="Tìm trạm quanh đây")],
            "location_permission_denied": True,
        }
    )

    assert result["missing_fields"] == ["current_location_text"]
    assert "nhập địa chỉ" in result["messages"][0].content
    assert result["next_action"] == "wait_for_user"


@pytest.mark.asyncio
async def test_typed_location_is_geocoded_and_confirmed_once(monkeypatch) -> None:
    geocoder = SimpleNamespace(
        forward=AsyncMock(
            return_value=SimpleNamespace(
                latitude=nodes.Decimal("20.994"),
                longitude=nodes.Decimal("105.809"),
                display_name="Vinhomes Ocean Park, Gia Lâm, Hà Nội",
                source="mapbox_geocoding",
            )
        )
    )
    monkeypatch.setattr(nodes, "GeocodingService", lambda: geocoder)

    proposed = await nodes._manual_location_update(
        {
            "messages": [nodes.HumanMessage(content="Vinhomes Ocean Park")],
            "missing_fields": ["current_location_text"],
        }
    )

    assert proposed is not None
    assert proposed["missing_fields"] == ["location_confirmation"]
    assert "Đúng không?" in proposed["validation_message"]

    confirmed = await nodes._manual_location_update(
        {
            "messages": [nodes.HumanMessage(content="Đúng rồi")],
            "missing_fields": ["location_confirmation"],
            "pending_location_confirmation": proposed[
                "pending_location_confirmation"
            ],
        }
    )

    assert confirmed is not None
    assert confirmed["missing_fields"] == []
    assert confirmed["current_location"]["latitude"] == 20.994
    assert confirmed["current_location"]["longitude"] == 105.809
    geocoder.forward.assert_awaited_once_with("Vinhomes Ocean Park")


@pytest.mark.asyncio
async def test_new_place_replaces_rejected_location_candidate(monkeypatch) -> None:
    geocoder = SimpleNamespace(
        forward=AsyncMock(
            return_value=SimpleNamespace(
                latitude=nodes.Decimal("20.990"),
                longitude=nodes.Decimal("105.730"),
                display_name="Vinhomes Thăng Long, An Khánh, Hà Nội",
                source="mapbox_geocoding",
            )
        )
    )
    monkeypatch.setattr(nodes, "GeocodingService", lambda: geocoder)
    stale = {
        "latitude": "20.998",
        "longitude": "105.701",
        "display_name": "Ngãi Cầu, An Khánh, Hà Nội",
        "source": "mapbox_geocoding",
    }

    result = await nodes._manual_location_update(
        {
            "messages": [nodes.HumanMessage(content="vinhomes thăng long")],
            "missing_fields": ["location_confirmation"],
            "pending_location_confirmation": stale,
        }
    )

    assert result is not None
    assert result["pending_location_confirmation"]["display_name"].startswith("Vinhomes")
    assert "Vinhomes Thăng Long" in result["validation_message"]
    geocoder.forward.assert_awaited_once_with(
        "vinhomes thăng long",
        proximity=(nodes.Decimal("20.998"), nodes.Decimal("105.701")),
    )


@pytest.mark.asyncio
async def test_charging_request_requires_location_after_permission_denial() -> None:
    result = await nodes.validate_required_data_node(
        {
            "vehicle_id": uuid.uuid4(),
            "location_permission_denied": True,
            "extracted_data": {
                "current_soc": 30,
                "target_soc": 80,
                "charge_immediately": True,
            },
        }
    )

    assert result["missing_fields"] == ["current_location_text"]
    assert result["next_action"] == "ask_missing_information"


@pytest.mark.asyncio
async def test_charging_request_never_treats_map_default_as_user_location() -> None:
    result = await nodes.validate_required_data_node(
        {
            "vehicle_id": uuid.uuid4(),
            "location_permission_denied": False,
            "extracted_data": {
                "current_soc": 30,
                "target_soc": 80,
                "charge_immediately": True,
            },
        }
    )

    assert result["missing_fields"] == ["current_location_text"]
    assert "vị trí thực" in result["validation_message"]
    assert result["next_action"] == "ask_missing_information"


@pytest.mark.asyncio
async def test_station_realtime_returns_focus_for_map(monkeypatch) -> None:
    station_id = uuid.uuid4()
    tool = AsyncMock(
        return_value={
            "ok": True,
            "data": {
                "station": {
                    "id": str(station_id),
                    "name": "Trạm Hồ Gươm",
                    "code": "HG-01",
                    "status": "active",
                    "available_connectors": 3,
                    "total_connectors": 4,
                    "current_power_kw": "22",
                    "available_grid_power_kw": "78",
                    "address": "Hoàn Kiếm",
                },
                "candidates": [],
            },
        }
    )
    monkeypatch.setattr(nodes, "get_realtime_station_information", SimpleNamespace(ainvoke=tool))
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(
            return_value=nodes.StationInformationExtraction(station_query="Hồ Gươm")
        ),
    )

    result = await nodes.get_station_realtime_node(
        {"user_id": uuid.uuid4()},
        {"configurable": {"db": object()}},
    )

    assert result["map_station_focus_id"] == str(station_id)
    assert result["map_station_ids"] == [str(station_id)]
    assert result["preferred_station_id"] == station_id
    assert "3/4 cổng trống" in result["messages"][0].content
    assert "công suất lưới" not in result["messages"][0].content
    assert "Tổng công suất" not in result["messages"][0].content


@pytest.mark.asyncio
async def test_explain_current_schedule_uses_live_session_details() -> None:
    result = await nodes.explain_schedule_node(
        {
            "messages": [nodes.HumanMessage(content="Xem lịch sạc hiện tại")],
            "tool_result": {
                "ok": True,
                "data": [
                    {
                        "status": "active",
                        "active_session": {
                            "station_name": "Trạm A",
                            "charger_name": "DC 150 kW #1",
                            "connector_number": 1,
                            "started_at": "2026-08-16T07:00:00+07:00",
                            "estimated_completion_at": "2026-08-16T08:30:00+07:00",
                            "current_soc": "62.50",
                            "current_power_kw": "120",
                            "estimated_current_total": "72500",
                            "energy_fee": "72500",
                            "idle_fee": "0",
                            "energy_rate_vnd_per_kwh": "3858",
                        },
                    }
                ],
            },
        }
    )

    answer = result["messages"][0].content
    assert "Trạm A" in answer
    assert "DC 150 kW, cổng 1" in answer
    assert "pin hiện tại 62.50%" in answer
    assert "72.500 VNĐ" in answer


@pytest.mark.asyncio
async def test_explain_schedule_lists_every_current_schedule() -> None:
    result = await nodes.explain_schedule_node(
        {
            "messages": [nodes.HumanMessage(content="Xem lịch sạc của tôi")],
            "tool_result": {
                "ok": True,
                "data": [
                    {
                        "status": "confirmed",
                        "planned_start_time": "2026-08-14T05:00:00+07:00",
                        "planned_end_time": "2026-08-14T06:00:00+07:00",
                        "expected_final_soc": "80.00",
                        "expected_cost": "100000",
                    },
                    {
                        "status": "proposed",
                        "planned_start_time": "2026-08-15T04:00:00+07:00",
                        "planned_end_time": "2026-08-15T05:00:00+07:00",
                        "expected_final_soc": "90.00",
                        "expected_cost": "120000",
                    },
                ],
            },
        }
    )

    content = result["messages"][0].content
    assert "1. đã xác nhận" in content
    assert "2. đang chờ bạn chọn trạm" in content


@pytest.mark.asyncio
async def test_explain_schedule_reports_no_current_schedule() -> None:
    result = await nodes.explain_schedule_node(
        {
            "messages": [nodes.HumanMessage(content="Xem lịch sạc của tôi")],
            "tool_result": {"ok": True, "data": []},
        }
    )

    assert result["messages"][0].content == ("Bạn hiện không có lịch sạc nào đang hoạt động hoặc sắp tới.")


@pytest.mark.asyncio
async def test_explain_schedule_uses_live_session_power_deterministically() -> None:
    result = await nodes.explain_schedule_node(
        {
            "messages": [nodes.HumanMessage(content="Xe có đang sạc không và công suất hiện tại bao nhiêu?")],
            "tool_result": {
                "ok": True,
                "data": {
                    "status": "active",
                    "active_session": {
                        "status": "charging",
                        "current_power_kw": "0.40",
                    },
                },
            },
        }
    )

    assert result["messages"][0].content == "Xe hiện đang sạc với công suất 0.40 kW."


@pytest.mark.asyncio
async def test_explain_schedule_reports_backend_total_without_hourly_breakdown() -> None:
    result = await nodes.explain_schedule_node(
        {
            "messages": [nodes.HumanMessage(content="Tổng tiền sạc hiện tại là bao nhiêu?")],
            "tool_result": {
                "ok": True,
                "data": {
                    "active_session": {
                        "status": "charging",
                        "current_soc": "68.00",
                        "current_power_kw": "22.00",
                        "estimated_current_total": "54784",
                    },
                },
            },
        }
    )

    assert result["messages"][0].content == (
        "Xe hiện đang sạc với SoC 68.00%, công suất 22.00 kW, tổng tạm tính 54784 VNĐ."
    )


@pytest.mark.asyncio
async def test_explain_urgent_schedule_tells_resident_to_leave_now(monkeypatch) -> None:
    llm = SimpleNamespace(
        ainvoke=AsyncMock(return_value=SimpleNamespace(content="Lịch sạc đã được đề xuất."))
    )
    monkeypatch.setattr(nodes, "_llm", lambda config: llm)

    result = await nodes.explain_schedule_node(
        {
            "messages": [nodes.HumanMessage(content="Sạc từ 10 lên 100, 19:30 lấy")],
            "optimization_result": {
                "ok": True,
                "data": {
                    "route_duration_minutes": "1.15",
                    "expected_final_soc": "85.32",
                    "optimization_reason": {
                        "deadline_urgent": True,
                        "is_partial_fulfillment": True,
                        "requested_target_soc": "100",
                        "station_recommendations": [],
                    },
                },
            },
        }
    )

    answer = result["messages"][0].content
    assert "dự kiến đạt tối đa 85.32%" in answer
    assert "xác nhận lịch và di chuyển tới trạm ngay" in answer
    assert "khoảng 1.15 phút" in answer


@pytest.mark.asyncio
async def test_explain_recommendation_displays_per_connector_power(monkeypatch) -> None:
    llm = SimpleNamespace(
        ainvoke=AsyncMock(return_value=SimpleNamespace(content="Lịch sạc đã được đề xuất."))
    )
    monkeypatch.setattr(nodes, "_llm", lambda config: llm)

    result = await nodes.explain_schedule_node(
        {
            "messages": [nodes.HumanMessage(content="Sạc ngay tại OCP3")],
            "optimization_result": {
                "ok": True,
                "data": {
                    "expected_final_soc": "70",
                    "optimization_reason": {
                        "requested_target_soc": "70",
                        "station_recommendations": [
                            {
                                "station_name": "Vinhomes Ocen Park 3",
                                "charger_name": "Sạc nhanh DC 30 kW #1",
                                "charger_max_power_kw": "60",
                                "connector_max_power_kw": "30",
                                "max_planned_power_kw": "30",
                            }
                        ],
                    },
                },
            },
        }
    )

    answer = result["messages"][0].content
    assert "(30 kW)" in answer
    assert "(60 kW)" not in answer


@pytest.mark.asyncio
async def test_verified_offer_explanation_is_natural_and_hides_internal_id() -> None:
    result = await nodes.explain_schedule_node(
        {
            "messages": [nodes.HumanMessage(content="sạc ngay")],
            "optimization_result": {
                "ok": True,
                "data": {
                    "decision_engine": "verified_m3_m4",
                    "offers": [
                        {
                            "id": "internal-offer-id",
                            "station_name": "Thời Đại 8",
                            "route_distance_km": "0.25",
                            "travel_minutes": 2,
                            "charging_start_at": "2026-08-24T00:30:00+07:00",
                            "completion_at": "2026-08-24T01:15:00+07:00",
                            "charger_code": "DC 150 kW",
                            "connector_number": 1,
                            "connector_max_power_kw": "150",
                        }
                    ],
                },
            },
        }
    )

    answer = result["messages"][0].content
    assert "Các trạm sạc phù hợp:" in answer
    assert "1. Thời Đại 8" in answer
    assert "\n   - Khoảng cách: 0.25 km, khoảng 2 phút" in answer
    assert "Công suất trụ: 150 kW" in answer
    assert "cổng" not in answer.casefold()
    assert "DC 150 kW" not in answer
    assert "internal-offer-id" not in answer


@pytest.mark.asyncio
async def test_list_user_vehicles_uses_authenticated_tool_data(monkeypatch) -> None:
    tool = AsyncMock(
        return_value={
            "ok": True,
            "data": [
                {
                    "name": "My EV",
                    "license_plate": "E2E-001",
                    "battery_capacity_kwh": "60.00",
                }
            ],
        }
    )
    monkeypatch.setattr(nodes, "list_user_vehicles", SimpleNamespace(ainvoke=tool))

    result = await nodes.list_user_vehicles_node({"user_id": uuid.uuid4()}, {"configurable": {"db": object()}})

    assert "My EV" in result["messages"][0].content
    assert "E2E-001" in result["messages"][0].content
    assert result["next_action"] == "end"


@pytest.mark.asyncio
async def test_resolve_vehicle_matches_follow_up_name(monkeypatch) -> None:
    selected_id = uuid.uuid4()
    tool = AsyncMock(
        return_value={
            "ok": True,
            "data": [
                {"id": str(selected_id), "name": "VinFast VF9", "license_plate": "29B-123.45"},
                {"id": str(uuid.uuid4()), "name": "Maybach S680", "license_plate": "29A-123.45"},
            ],
        }
    )
    monkeypatch.setattr(nodes, "list_user_vehicles", SimpleNamespace(ainvoke=tool))

    result = await nodes.resolve_vehicle_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="VinFast")],
            "missing_fields": ["vehicle_id"],
            "extracted_data": {},
        },
        {"configurable": {"db": object()}},
    )

    assert result["vehicle_id"] == selected_id
    assert result["missing_fields"] == []
    assert result["next_action"] == "validate_required_data"
    assert tool.await_args.args[0]["available_for_new_request"] is True


@pytest.mark.asyncio
async def test_resolve_vehicle_prefers_trusted_frontend_selection(monkeypatch) -> None:
    selected_id = uuid.uuid4()
    tool = AsyncMock(
        return_value={
            "ok": True,
            "data": [
                {
                    "id": str(selected_id),
                    "name": "VinFast VF 8 Plus",
                    "license_plate": "30E-888.88",
                },
                {
                    "id": str(uuid.uuid4()),
                    "name": "VinFast VF 9 Plus",
                    "license_plate": "30E-999.99",
                },
            ],
        }
    )
    monkeypatch.setattr(nodes, "list_user_vehicles", SimpleNamespace(ainvoke=tool))

    result = await nodes.resolve_vehicle_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="Sạc lên 80%")],
            "selected_vehicle_id": selected_id,
            "extracted_data": {},
        },
        {"configurable": {"db": object()}},
    )

    assert result["vehicle_id"] == selected_id
    assert result["extracted_data"]["vehicle_id"] == selected_id
    assert result["next_action"] == "validate_required_data"


@pytest.mark.asyncio
async def test_resolve_vehicle_number_uses_the_options_already_shown(monkeypatch) -> None:
    first_id = uuid.uuid4()
    second_id = uuid.uuid4()
    tool = AsyncMock(side_effect=AssertionError("vehicle list must not be queried again"))
    monkeypatch.setattr(nodes, "list_user_vehicles", SimpleNamespace(ainvoke=tool))

    result = await nodes.resolve_vehicle_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="2")],
            "missing_fields": ["vehicle_id"],
            "vehicle_options": [
                {"id": str(first_id), "name": "VF 9 Plus", "license_plate": "30A-123.45"},
                {"id": str(second_id), "name": "Nerio Green", "license_plate": "36A-036.63"},
            ],
            "extracted_data": {},
        },
        {"configurable": {"db": object()}},
    )

    assert result["vehicle_id"] == second_id
    assert result["extracted_data"]["vehicle_id"] == second_id
    tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_resolve_vehicle_recognizes_model_in_initial_sentence(monkeypatch) -> None:
    maybach_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "list_user_vehicles",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": [
                        {"id": str(uuid.uuid4()), "name": "VinFast VF9", "license_plate": "29B-123.45"},
                        {"id": str(maybach_id), "name": "Maybach S680", "license_plate": "29A-123.45"},
                    ],
                }
            )
        ),
    )

    result = await nodes.resolve_vehicle_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="Tôi cần sạc xe Maybach")],
            "extracted_data": {},
        },
        {"configurable": {"db": object()}},
    )

    assert result["vehicle_id"] == maybach_id


@pytest.mark.asyncio
async def test_resolve_vehicle_matches_compact_vf6_model_in_full_request(monkeypatch) -> None:
    vf6_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "list_user_vehicles",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": [
                        {"id": str(vf6_id), "name": "VinFast VF 6", "license_plate": "36X-366.66"},
                        {"id": str(uuid.uuid4()), "name": "VinFast VF 8 Plus", "license_plate": "36A-036.36"},
                    ],
                }
            )
        ),
    )

    result = await nodes.resolve_vehicle_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="sạc xe VF 6")],
            "extracted_data": {},
        },
        {"configurable": {"db": object()}},
    )

    assert result["vehicle_id"] == vf6_id
    assert result["next_action"] == "validate_required_data"


@pytest.mark.asyncio
async def test_vehicle_question_lists_trusted_options_without_requesting_ids() -> None:
    result = await nodes.ask_missing_information_node(
        {
            "missing_fields": ["vehicle_id"],
            "tool_result": {
                "data": [
                    {"name": "VinFast VF9", "license_plate": "29B-123.45"},
                    {"name": "Maybach S680", "license_plate": "29A-123.45"},
                ]
            },
        }
    )

    content = result["messages"][0].content
    assert "VinFast VF9" in content and "Maybach S680" in content
    assert "ID" not in content


@pytest.mark.asyncio
async def test_new_charge_with_multiple_available_vehicles_requires_selection(
    monkeypatch,
) -> None:
    vehicles = [
        {
            "id": str(uuid.uuid4()),
            "name": "VF 9 Plus",
            "license_plate": "30A-123.45",
        },
        {
            "id": str(uuid.uuid4()),
            "name": "Nerio Green",
            "license_plate": "36A-036.63",
        },
    ]
    monkeypatch.setattr(
        nodes,
        "list_user_vehicles",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={"ok": True, "data": vehicles}
            )
        ),
    )

    result = await nodes.resolve_vehicle_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="sạc xe ngay")],
            "extracted_data": {"charge_immediately": True},
        },
        {"configurable": {"db": object()}},
    )

    assert result["missing_fields"] == ["vehicle_id"]
    assert result["vehicle_options"] == vehicles
    assert result["next_action"] == "ask_missing_information"


@pytest.mark.asyncio
async def test_resolve_update_asks_when_user_has_multiple_requests(monkeypatch) -> None:
    requests = [
        {
            "id": str(uuid.uuid4()),
            "vehicle_id": str(uuid.uuid4()),
            "vehicle_name": "VinFast VF 8",
            "license_plate": "30A-111.11",
            "target_soc": "80.00",
            "departure_time": "2026-08-14T07:00:00+07:00",
        },
        {
            "id": str(uuid.uuid4()),
            "vehicle_id": str(uuid.uuid4()),
            "vehicle_name": "VinFast VF 9",
            "license_plate": "30A-222.22",
            "target_soc": "90.00",
            "departure_time": "2026-08-14T08:00:00+07:00",
        },
    ]
    monkeypatch.setattr(
        nodes,
        "list_updatable_charging_requests",
        SimpleNamespace(ainvoke=AsyncMock(return_value={"ok": True, "data": requests})),
    )

    result = await nodes.resolve_charging_request_update_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="Đổi mục tiêu lên 95%")],
            "extracted_data": {"target_soc": 95},
        },
        {"configurable": {"db": object()}},
    )

    assert result["missing_fields"] == ["charging_request_id"]
    assert result["next_action"] == "ask_charging_request_update_information"


@pytest.mark.asyncio
async def test_resolve_update_matches_compact_vehicle_model(monkeypatch) -> None:
    selected_id = uuid.uuid4()
    requests = [
        {
            "id": str(selected_id),
            "vehicle_id": str(uuid.uuid4()),
            "vehicle_name": "VinFast VF 8",
            "license_plate": "30A-111.11",
        },
        {
            "id": str(uuid.uuid4()),
            "vehicle_id": str(uuid.uuid4()),
            "vehicle_name": "VinFast VF 9",
            "license_plate": "30A-222.22",
        },
    ]
    monkeypatch.setattr(
        nodes,
        "list_updatable_charging_requests",
        SimpleNamespace(ainvoke=AsyncMock(return_value={"ok": True, "data": requests})),
    )

    result = await nodes.resolve_charging_request_update_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="Đổi xe VF8 lên 95%")],
            "extracted_data": {"target_soc": 95},
        },
        {"configurable": {"db": object()}},
    )

    assert result["charging_request_id"] == selected_id


@pytest.mark.asyncio
async def test_update_validation_uses_user_provided_request_soc(
    monkeypatch,
) -> None:
    request_id = uuid.uuid4()
    active_tool = AsyncMock(
        return_value={
            "ok": True,
            "data": [
                {
                    "request_id": str(request_id),
                    "current_soc": "90.00",
                    "status": "charging",
                }
            ],
        }
    )
    monkeypatch.setattr(
        nodes,
        "get_active_charging_session",
        SimpleNamespace(ainvoke=active_tool),
    )

    result = await nodes.validate_charging_request_update_node(
        {
            "user_id": uuid.uuid4(),
            "charging_request_id": request_id,
            "extracted_data": {"target_soc": 80},
            "tool_result": {"ok": True, "data": {"current_soc": "10.00"}},
        },
        {"configurable": {"db": object()}},
    )

    assert result["missing_fields"] == []
    assert result["extracted_data"]["target_soc"] == 80
    assert result["validation_message"] is None
    assert result["next_action"] == "update_charging_request"
    active_tool.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancel_without_stale_state_resolves_single_current_request(
    monkeypatch,
) -> None:
    request_id = uuid.uuid4()
    vehicle_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.CancelChargingRequestExtraction()),
    )
    monkeypatch.setattr(
        nodes,
        "list_updatable_charging_requests",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": [
                        {
                            "id": str(request_id),
                            "vehicle_id": str(vehicle_id),
                            "vehicle_name": "VinFast VF 8",
                            "license_plate": "30A-111.11",
                        }
                    ],
                }
            )
        ),
    )

    result = await nodes.resolve_cancel_charging_request_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="Hủy lịch sạc")],
        },
        {"configurable": {"db": object()}},
    )

    assert result["charging_request_id"] == request_id
    assert result["next_action"] == "cancel_charging_request"


@pytest.mark.asyncio
async def test_update_request_mutates_same_id_then_reoptimizes(monkeypatch) -> None:
    request_id = uuid.uuid4()
    update_tool = AsyncMock(
        return_value={"ok": True, "data": {"id": str(request_id), "status": "waiting"}}
    )
    monkeypatch.setattr(
        nodes,
        "get_active_charging_session",
        SimpleNamespace(ainvoke=AsyncMock(return_value={"ok": True, "data": []})),
    )
    monkeypatch.setattr(
        nodes, "update_charging_request", SimpleNamespace(ainvoke=update_tool)
    )

    result = await nodes.update_charging_request_node(
        {
            "user_id": uuid.uuid4(),
            "charging_request_id": request_id,
            "extracted_data": {"target_soc": 90},
        },
        {"configurable": {"db": object()}},
    )

    assert result["next_action"] == "optimize_charging_request"
    assert update_tool.await_args.args[0]["charging_request_id"] == request_id


@pytest.mark.asyncio
async def test_update_confirmed_request_routes_through_approval(monkeypatch) -> None:
    request_id = uuid.uuid4()
    session_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "get_active_charging_session",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": [
                        {
                            "id": str(session_id),
                            "request_id": str(request_id),
                            "status": "starting",
                            "current_soc": "90.00",
                            "current_power_kw": "0",
                        }
                    ],
                }
            )
        ),
    )

    result = await nodes.update_charging_request_node(
        {
            "user_id": uuid.uuid4(),
            "charging_request_id": request_id,
            "extracted_data": {"target_soc": 80},
        },
        {"configurable": {"db": object()}},
    )

    assert result["next_action"] == "create_approval_request"
    assert result["pending_action"]["action_type"] == "reschedule"
    assert result["pending_action"]["proposed_value"]["target_soc"] == "80"


@pytest.mark.asyncio
async def test_direct_optimize_resolves_single_owned_request(monkeypatch) -> None:
    request_id = uuid.uuid4()
    offer_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "list_updatable_charging_requests",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": [{"id": str(request_id), "vehicle_id": str(uuid.uuid4())}],
                }
            )
        ),
    )
    optimize_tool = AsyncMock(return_value={
        "ok": True,
        "data": {"offers": [{"id": str(offer_id), "station_id": str(uuid.uuid4())}]},
    })
    monkeypatch.setattr(
        nodes, "recommend_verified_charging_request", SimpleNamespace(ainvoke=optimize_tool)
    )

    result = await nodes.optimize_charging_request_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="Tối ưu lại lịch sạc")],
        },
        {"configurable": {"db": object()}},
    )

    assert result["charging_request_id"] == request_id
    assert result["verified_offers"][0]["id"] == str(offer_id)


@pytest.mark.asyncio
async def test_direct_optimize_deduplicates_requests_for_same_vehicle(
    monkeypatch,
) -> None:
    newest_id = uuid.uuid4()
    vehicle_id = uuid.uuid4()
    candidates = [
        {
            "id": str(newest_id),
            "vehicle_id": str(vehicle_id),
            "vehicle_model_name": "VF 7 Plus",
            "license_plate": "29A-123.45",
            "status": "pending",
            "departure_time": "2099-01-02T00:00:00+00:00",
        },
        {
            "id": str(uuid.uuid4()),
            "vehicle_id": str(vehicle_id),
            "vehicle_model_name": "VF 7 Plus",
            "license_plate": "29A-123.45",
            "status": "scheduled",
            "departure_time": "2099-01-01T00:00:00+00:00",
        },
    ]
    monkeypatch.setattr(
        nodes,
        "list_updatable_charging_requests",
        SimpleNamespace(
            ainvoke=AsyncMock(return_value={"ok": True, "data": candidates})
        ),
    )
    optimize_tool = AsyncMock(return_value={"ok": True, "data": {"offers": []}})
    monkeypatch.setattr(
        nodes, "recommend_verified_charging_request", SimpleNamespace(ainvoke=optimize_tool)
    )

    result = await nodes.optimize_charging_request_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="Tối ưu lại lịch sạc")],
        },
        {"configurable": {"db": object()}},
    )

    assert result["charging_request_id"] == newest_id
    assert optimize_tool.await_args.args[0]["charging_request_id"] == newest_id


@pytest.mark.asyncio
async def test_optimize_vehicle_choice_accepts_number_and_model_alias(
    monkeypatch,
) -> None:
    first_request_id = uuid.uuid4()
    selected_request_id = uuid.uuid4()
    candidates = [
        {
            "id": str(first_request_id),
            "vehicle_id": str(uuid.uuid4()),
            "vehicle_model_name": "VF 8",
            "license_plate": "30A-111.11",
            "status": "pending",
        },
        {
            "id": str(selected_request_id),
            "vehicle_id": str(uuid.uuid4()),
            "vehicle_model_name": "VF 7 Plus",
            "license_plate": "29A-123.45",
            "status": "pending",
        },
    ]
    monkeypatch.setattr(
        nodes,
        "list_updatable_charging_requests",
        SimpleNamespace(
            ainvoke=AsyncMock(return_value={"ok": True, "data": candidates})
        ),
    )
    optimize_tool = AsyncMock(return_value={"ok": True, "data": {"offers": []}})
    monkeypatch.setattr(
        nodes, "recommend_verified_charging_request", SimpleNamespace(ainvoke=optimize_tool)
    )

    result = await nodes.optimize_charging_request_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="VF7")],
        },
        {"configurable": {"db": object()}},
    )

    assert result["charging_request_id"] == selected_request_id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        ("at least one charger is required", "chưa tìm thấy trụ sạc phù hợp"),
        ("departure_time must be in the future", "phải nằm trong tương lai"),
    ],
)
async def test_error_handler_never_exposes_optimizer_english(
    detail: str,
    expected: str,
) -> None:
    result = await nodes.handle_error_node(
        {"error_code": "business_rule_violation", "error_message": detail}
    )

    assert expected in result["messages"][0].content
    assert detail not in result["messages"][0].content


@pytest.mark.asyncio
async def test_error_handler_describes_unresolved_verification_as_retryable() -> None:
    detail = "No solver-verified charging offer: NO_VERIFIED_FEASIBLE_OFFER"

    result = await nodes.handle_error_node(
        {"error_code": "verification_unresolved", "error_message": detail}
    )

    assert "chưa kịp xác minh" in result["messages"][0].content
    assert detail not in result["messages"][0].content


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("proven_infeasible", "Solver đã xác minh"),
        ("stale_decision", "đã hết hiệu lực"),
        ("revalidation_required", "không còn vượt qua bước tái kiểm tra"),
    ],
)
async def test_error_handler_preserves_decision_verdict_semantics(
    code: str, expected: str
) -> None:
    result = await nodes.handle_error_node({"error_code": code})

    assert expected in result["messages"][0].content


@pytest.mark.asyncio
async def test_general_why_question_uses_persisted_verified_offer_without_llm() -> None:
    result = await nodes.general_response_node(
        {
            "messages": [nodes.HumanMessage(content="Tại sao lại chọn trạm này?")],
            "verified_offers": [
                {
                    "station_name": "Trạm C",
                    "travel_minutes": 12,
                    "routing_source": "mapbox_driving",
                    "canonical_rank": 1,
                    "economic_rank": 2,
                    "diagnostic_reasons": ["TIME_LIMIT_UNRESOLVED"],
                }
            ],
        }
    )

    message = result["messages"][0].content
    assert "Trạm C" in message
    assert "solver" in message
    assert "verifier" in message
    assert "12 phút" in message
    assert "chưa ràng buộc" in message


@pytest.mark.asyncio
async def test_sensitive_unplug_marks_physical_release(monkeypatch) -> None:
    session_id = uuid.uuid4()
    monkeypatch.setattr(
        nodes,
        "_structured",
        AsyncMock(return_value=nodes.SensitiveActionExtraction(action_type="stop_charging")),
    )
    monkeypatch.setattr(
        nodes,
        "get_active_charging_session",
        SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "ok": True,
                    "data": [
                        {
                            "id": str(session_id),
                            "vehicle_model_name": "VinFast VF 8",
                            "license_plate": "30A-111.11",
                            "current_power_kw": "22",
                        }
                    ],
                }
            )
        ),
    )

    result = await nodes.extract_sensitive_action_node(
        {
            "user_id": uuid.uuid4(),
            "messages": [nodes.HumanMessage(content="Rút sạc xe 30A-111.11")],
        },
        {"configurable": {"db": object()}},
    )

    assert result["pending_action"]["proposed_value"]["unplug_after_stop"] is True
    assert result["charging_session_id"] == session_id

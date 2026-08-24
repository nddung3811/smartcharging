from src.product.conversation import (
    build_conversation_response,
    build_openai_conversation_request,
    build_operator_response,
    conversation_facts,
    enhance_conversation_response,
    enrich_conversation_facts,
)


def test_conversation_facts_accumulate_across_vietnamese_turns() -> None:
    turns = [
        {
            "role": "driver",
            "content": "Xe của tôi là VF 8 Plus, pin hiện tại 15%, muốn sạc lên 80%.",
        },
        {"role": "assistant", "content": "Bạn cần sạc xong lúc nào?"},
        {"role": "driver", "content": "Trước 22:30 hôm nay."},
        {"role": "driver", "content": "Tôi đang ở 43 Lương Khánh Thiện, Hà Nội."},
    ]
    facts = conversation_facts(turns)
    assert facts == {
        "vehicle_model": "VF 8 Plus",
        "current_soc_percent": "15",
        "target_soc_percent": "80",
        "required_energy_kwh": None,
        "deadline": "22:30",
        "deadline_at": facts["deadline_at"],
        "location_text": "43 Lương Khánh Thiện, Hà Nội",
        "location_query": None,
        "connector_type": None,
    }
    assert facts["deadline_at"].endswith("22:30:00+07:00")
    response = build_conversation_response({"projection": {}}, turns)
    assert response["missing_fields"] == []
    assert "Mình đã nhớ" in response["reply"]
    assert response["mode"] == "DETERMINISTIC_CONTEXT"


def test_conversation_understands_natural_deadline_and_area_across_follow_up() -> None:
    turns = [
        {"role": "driver", "content": "Tôi cần sạc xe"},
        {
            "role": "driver",
            "content": "xe VF8, pin 18% muốn lên trên 70%, sạc xong trước 5h chiều nay, khu vực quan VinUni",
        },
        {"role": "driver", "content": "5 giờ hôm nay đây"},
    ]

    facts = conversation_facts(turns)
    response = build_conversation_response({"projection": {}}, turns)

    assert facts["vehicle_model"] == "VF8"
    assert facts["current_soc_percent"] == "18"
    assert facts["target_soc_percent"] == "70"
    assert facts["deadline"] == "17:00"
    assert facts["deadline_at"].endswith("17:00:00+07:00")
    assert facts["location_text"] == "VinUni"
    assert response["missing_fields"] == []
    assert "Thông tin hội thoại đã đủ" in response["reply"]


def test_conversation_response_uses_only_current_persisted_offers() -> None:
    request = {
        "projection": {
            "offers": [
                {
                    "station_id": "vn-c-hno0418",
                    "station": {"name": "Vinhomes Times City"},
                }
            ]
        }
    }
    response = build_conversation_response(
        request,
        [{"role": "driver", "content": "Tình trạng phương án hiện tại thế nào?"}],
    )
    assert "1 phương án đã xác minh" in response["reply"]
    assert "Vinhomes Times City" in response["reply"]
    assert response["missing_fields"] == []


def test_operator_response_reads_requested_offer_without_mutating_authority() -> None:
    request = {
        "request_id": "request-one",
        "version": 4,
        "projection": {
            "offers": [
                {"station_id": "station-one", "station": {"name": "Trạm Một"}, "travel_minutes": 4},
                {"station_id": "station-two", "station": {"name": "Trạm Hai"}, "travel_minutes": 7},
            ]
        },
    }

    response = build_operator_response(request, [], "Còn phương án thứ 2 thì sao?")

    assert "Trạm Hai" in response["reply"]
    assert response["evidence_refs"] == ["request:request-one:v4", "station:station-two"]
    assert response["mode"] == "GROUNDED_READ_ONLY"


def test_live_conversation_can_rephrase_but_cannot_invent_numbers() -> None:
    fallback = {"reply": "Hiện có 3 phương án đã xác minh.", "mode": "GROUNDED_READ_ONLY"}
    accepted = enhance_conversation_response(
        fallback,
        context={"offers": 3},
        live_completion=lambda _: {"reply": "Mình đang thấy 3 phương án đã được kiểm tra."},
    )
    rejected = enhance_conversation_response(
        fallback,
        context={"offers": 3},
        live_completion=lambda _: {"reply": "Có 4 phương án phù hợp."},
    )

    assert accepted["mode"] == "OPENAI_RESPONSES"
    assert rejected == fallback
    request = build_openai_conversation_request({"context": {}}, model="test-model")
    assert request["store"] is False
    assert request["text"]["format"]["strict"] is True


def test_live_conversation_facts_can_add_location_query_but_not_operational_state() -> None:
    turns = [{"role": "driver", "content": "Tôi cần sạc xe VF8 từ 18% lên 70% quanh VinUni trước 5h chiều nay."}]
    baseline = conversation_facts(turns)

    facts, mode, reply = enrich_conversation_facts(
        baseline,
        turns=turns,
        live_completion=lambda _: {
            "reply": "Mình đã hiểu.",
            "facts": {
                "vehicle_model": "VF8",
                "current_soc_percent": 18,
                "target_soc_percent": 70,
                "required_energy_kwh": None,
                "deadline": "17:00",
                "location_text": "VinUni",
                "location_query": "VinUniversity, Vinhomes Ocean Park, Gia Lâm, Hà Nội",
                "connector_type": "CCS2",
            },
            "station_id": "invented-station",
            "latitude": 21.0,
        },
    )

    assert mode == "OPENAI_FACT_EXTRACTION"
    assert reply == "Mình đã hiểu."
    assert facts["location_text"] == "VinUni"
    assert facts["location_query"] == "VinUniversity, Vinhomes Ocean Park, Gia Lâm, Hà Nội"
    assert facts["deadline"] == "17:00"
    assert "station_id" not in facts
    assert "latitude" not in facts


def test_conversation_understands_vietnamese_half_hour_and_area() -> None:
    facts = conversation_facts(
        [
            {"role": "driver", "content": "Xe VF 7 Plus, pin 18% muốn lên 80%."},
            {"role": "driver", "content": "sạc trong hôm nay trước 5 rưỡi chiều quanh hoàng mai"},
        ]
    )

    assert facts["deadline"] == "17:30"
    assert facts["deadline_at"].endswith("17:30:00+07:00")
    assert facts["location_text"] == "hoàng mai"
    assert build_conversation_response({"projection": {}}, [], facts_override=facts)["missing_fields"] == []


def test_driver_and_operator_assistants_share_grounded_charging_context() -> None:
    request = {
        "request_id": "request-runtime",
        "version": 8,
        "status": "ACTIVE_CHARGING",
        "projection": {
            "charging_session": {
                "charging_session_id": "charging-one",
                "status": "CHARGING",
                "remaining_energy_kwh": 4.5,
                "estimated_completion_at": "2026-08-24T03:30:00Z",
                "eta_reason_code": "ESTIMATE_DELAYED",
            }
        },
    }
    driver = build_conversation_response(
        request, [{"role": "driver", "content": "Xe đang sạc thế nào, khi nào xong?"}]
    )
    operator = build_operator_response(request, [], "Trạng thái sạc và ETA hiện tại?")

    assert driver["mode"] == "GROUNDED_RUNTIME_CONTEXT"
    assert "4.5 kWh" in driver["reply"]
    assert driver["reply"] == operator["reply"]
    assert "charging-session:charging-one" in operator["evidence_refs"]

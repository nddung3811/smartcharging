from src.product.conversation import (
    build_conversation_response,
    build_openai_conversation_request,
    build_operator_response,
    conversation_facts,
    enhance_conversation_response,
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
        "connector_type": None,
    }
    assert facts["deadline_at"].endswith("22:30:00+07:00")
    response = build_conversation_response({"projection": {}}, turns)
    assert response["missing_fields"] == []
    assert "Mình đã nhớ" in response["reply"]
    assert response["mode"] == "DETERMINISTIC_CONTEXT"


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

from src.product.explanations import (
    build_offer_fact_bundle,
    build_openai_request,
    explain_offer,
    parse_openai_response,
)


def request_with_verified_offer() -> dict:
    return {
        "request_id": "request-one",
        "version": 4,
        "projection": {
            "canonical_request": {"energy_deadline_at": "2026-08-24T05:40:00+07:00"},
            "offers": [
                {
                    "station_id": "vn-c-hno0418",
                    "status": "VERIFIED_FEASIBLE",
                    "verification_status": "PASS",
                    "recommendation_label": "Tiết kiệm nhất",
                    "travel_time_min": 5,
                    "road_distance_km": 3.5,
                    "charger_power_kw": 180,
                    "connector": "CCS2",
                    "completion_minute": 190,
                    "routing_source": "OSRM_TABLE",
                    "operational_state_provenance": "P036_SIMULATED",
                    "source_version": "source-one",
                    "station": {"name": "Vinhomes Times City"},
                    "economic": {
                        "estimated_procurement_cost": "21600.000",
                        "economic_rank": 1,
                    },
                }
            ],
        },
    }


def test_fact_bundle_uses_only_current_verified_offer() -> None:
    facts = build_offer_fact_bundle(request_with_verified_offer(), "vn-c-hno0418")
    assert facts["station_name"] == "Vinhomes Times City"
    assert facts["estimated_cost_vnd"] == "21600.000"
    assert facts["travel_time_min"] == 5


def test_deterministic_explanation_preserves_facts_as_separate_artifact() -> None:
    facts = build_offer_fact_bundle(request_with_verified_offer(), "vn-c-hno0418")
    explanation = explain_offer(facts)
    assert explanation["mode"] == "DETERMINISTIC_FALLBACK"
    assert explanation["facts"] == facts
    assert "chi phí" in explanation["summary"].casefold()


def test_live_prose_is_accepted_only_when_it_contains_no_new_numbers() -> None:
    facts = build_offer_fact_bundle(request_with_verified_offer(), "vn-c-hno0418")
    accepted = explain_offer(
        facts,
        live_completion=lambda _: {
            "summary": "Phương án này cân bằng tốt chi phí và thời gian.",
            "reasons": ["Dữ liệu đã kiểm tra cho thấy phương án phù hợp với hạn hoàn tất."],
        },
    )
    rejected = explain_offer(
        facts,
        live_completion=lambda _: {
            "summary": "Chỉ mất 5 phút di chuyển.",
            "reasons": ["Tiết kiệm 20 phần trăm."],
        },
    )
    assert accepted["mode"] == "OPENAI_RESPONSES"
    assert rejected["mode"] == "DETERMINISTIC_FALLBACK"


def test_openai_responses_payload_is_strict_stateless_and_bounded() -> None:
    payload = build_openai_request({"verified": True}, model="test-model")
    assert payload["model"] == "test-model"
    assert payload["store"] is False
    assert payload["max_output_tokens"] == 240
    assert payload["text"]["format"]["type"] == "json_schema"
    assert payload["text"]["format"]["strict"] is True
    parsed = parse_openai_response(
        {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": '{"summary":"Phù hợp","reasons":["Đã kiểm tra"]}',
                        }
                    ],
                }
            ]
        }
    )
    assert parsed == {"summary": "Phù hợp", "reasons": ["Đã kiểm tra"]}

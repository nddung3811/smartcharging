from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import src.api.routes.product_v2 as product_v2_routes
from src.product.main import app
from src.product.persistence import DurableRequestService, database_from_url
from src.product.session_tokens import AnonymousSessionSigner


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    database = database_from_url(f"sqlite:///{(tmp_path / 'api.db').as_posix()}", app_env="test")
    database.create_schema_for_test()
    service = DurableRequestService(database)
    signer = AnonymousSessionSigner.from_text("test-session-signing-key-with-at-least-32-bytes")
    monkeypatch.setattr(product_v2_routes, "durable_request_service", lambda: service)
    monkeypatch.setattr(product_v2_routes, "anonymous_session_signer", lambda: signer)
    return TestClient(app)


def create_session(client: TestClient) -> tuple[str, dict[str, str]]:
    response = client.post("/api/product/v2/driver/sessions")
    assert response.status_code == 201
    payload = response.json()
    return payload["session_id"], {
        "Authorization": f"Bearer {payload['session_token']}",
        "X-Driver-Session": payload["session_id"],
    }


def test_driver_request_uuid_history_idempotency_and_operator_projection(client: TestClient) -> None:
    session_id, headers = create_session(client)
    first = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "create-request-one"},
        json={"utterance": "Tôi cần sạc trước 21:00"},
    )
    assert first.status_code == 201
    repeated = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "create-request-one"},
        json={"utterance": "Tôi cần sạc trước 21:00"},
    )
    second = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "create-request-two"},
        json={"utterance": "Tôi cần sạc trước 22:00"},
    )

    assert repeated.json()["request_id"] == first.json()["request_id"]
    assert second.json()["request_id"] != first.json()["request_id"]
    assert first.json()["driver_session_id"] == session_id
    history = client.get("/api/product/v2/driver/requests", headers=headers)
    assert [item["request_id"] for item in history.json()["requests"]] == [
        first.json()["request_id"],
        second.json()["request_id"],
    ]
    operator = client.get("/api/product/v2/operator/requests")
    assert len(operator.json()["requests"]) == 2
    created_version = first.json()["version"]

    selection = client.post(
        f"/api/product/v2/driver/requests/{first.json()['request_id']}/selection",
        headers={**headers, "Idempotency-Key": "select-station-one"},
        json={"station_id": "station-c", "expected_version": created_version},
    )
    assert selection.status_code == 200
    assert selection.json()["status"] == "REVALIDATING"
    assert selection.json()["projection"]["selection_intent"] == {"station_id": "station-c"}
    repeated_selection = client.post(
        f"/api/product/v2/driver/requests/{first.json()['request_id']}/selection",
        headers={**headers, "Idempotency-Key": "select-station-one"},
        json={"station_id": "station-c", "expected_version": created_version},
    )
    assert repeated_selection.json()["version"] == created_version + 2
    stale_selection = client.post(
        f"/api/product/v2/driver/requests/{first.json()['request_id']}/selection",
        headers={**headers, "Idempotency-Key": "select-station-stale"},
        json={"station_id": "station-b", "expected_version": created_version},
    )
    assert stale_selection.status_code == 409


def test_driver_cannot_read_another_session_request(client: TestClient) -> None:
    _, first_headers = create_session(client)
    created = client.post(
        "/api/product/v2/driver/requests",
        headers={**first_headers, "Idempotency-Key": "create-private-one"},
        json={"utterance": "Yêu cầu riêng"},
    ).json()
    _, second_headers = create_session(client)
    response = client.get(
        f"/api/product/v2/driver/requests/{created['request_id']}",
        headers=second_headers,
    )
    assert response.status_code == 404


def test_location_update_enqueues_new_run_and_event_polling_resumes_from_cursor(client: TestClient) -> None:
    _, headers = create_session(client)
    created = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "create-location-one"},
        json={"utterance": "Tìm trạm từ vị trí hiện tại"},
    ).json()
    location = client.post(
        f"/api/product/v2/driver/requests/{created['request_id']}/location",
        headers={**headers, "Idempotency-Key": "set-location-one"},
        json={
            "latitude": 21.012,
            "longitude": 105.849,
            "connector_type": "CCS2",
            "required_energy_kwh": 11.2,
            "max_power_kw": 36,
            "energy_deadline_at": "2026-08-25T01:30:00+07:00",
            "candidate_limit": 10,
            "expected_version": created["version"],
        },
    )
    assert location.status_code == 202
    assert location.json()["status"] == "OPTIMIZING"
    assert location.json()["projection"]["canonical_request"]["latitude"] == 21.012
    events = client.get(
        f"/api/product/v2/driver/requests/{created['request_id']}/events",
        headers=headers,
    ).json()
    assert [event["event_type"] for event in events["events"]] == [
        "REQUEST_SUBMITTED",
        "OPTIMIZATION_QUEUED",
        "LOCATION_UPDATED",
    ]
    resumed = client.get(
        f"/api/product/v2/driver/requests/{created['request_id']}/events",
        headers=headers,
        params={"after_sequence": events["next_cursor"]},
    ).json()
    assert resumed == {"events": [], "next_cursor": events["next_cursor"]}


def test_refresh_reads_and_explicit_reset_deletes_only_current_session(client: TestClient) -> None:
    _, first_headers = create_session(client)
    _, second_headers = create_session(client)
    for headers, key in ((first_headers, "create-reset-one"), (second_headers, "create-reset-two")):
        client.post(
            "/api/product/v2/driver/requests",
            headers={**headers, "Idempotency-Key": key},
            json={"utterance": "Cần sạc"},
        )

    first_read = client.get("/api/product/v2/driver/requests", headers=first_headers)
    second_read = client.get("/api/product/v2/driver/requests", headers=first_headers)
    assert second_read.json() == first_read.json()

    reset = client.post(
        "/api/product/v2/driver/demo/reset",
        headers=first_headers,
        json={"confirmation": "RESET_MY_DEMO"},
    )
    assert reset.json() == {"deleted_requests": 1}
    assert client.get("/api/product/v2/driver/requests", headers=first_headers).json()["requests"] == []
    assert len(client.get("/api/product/v2/driver/requests", headers=second_headers).json()["requests"]) == 1


def test_invalid_session_and_idempotency_conflict_are_explicit(client: TestClient) -> None:
    invalid = client.get(
        "/api/product/v2/driver/requests",
        headers={"Authorization": "Bearer invalid"},
    )
    assert invalid.status_code == 401

    _, headers = create_session(client)
    first = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "conflicting-key"},
        json={"utterance": "Yêu cầu một"},
    )
    assert first.status_code == 201
    conflict = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "conflicting-key"},
        json={"utterance": "Yêu cầu khác"},
    )
    assert conflict.status_code == 409


def test_operator_runtime_event_enqueues_reoptimization_once(client: TestClient) -> None:
    _, headers = create_session(client)
    created = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "create-runtime-one"},
        json={"utterance": "Tìm trạm từ vị trí hiện tại"},
    ).json()
    client.post(
        f"/api/product/v2/driver/requests/{created['request_id']}/location",
        headers={**headers, "Idempotency-Key": "runtime-location-one"},
        json={
            "latitude": 21.012,
            "longitude": 105.849,
            "connector_type": "CCS2",
            "required_energy_kwh": 11.2,
            "max_power_kw": 36,
            "energy_deadline_at": "2026-08-25T01:30:00+07:00",
            "candidate_limit": 10,
            "expected_version": created["version"],
        },
    )
    payload = {
        "event_id": "runtime-fault-one",
        "reason": "CHARGER_FAULT",
        "request_id": created["request_id"],
        "payload": {"station_id": "vn-c-hno0024"},
    }
    first = client.post("/api/product/v2/operator/reoptimization-events", json=payload)
    repeated = client.post("/api/product/v2/operator/reoptimization-events", json=payload)
    assert first.status_code == 202
    assert first.json()["queued_count"] == 1
    assert repeated.json()["queued_count"] == 0


def test_operator_compact_queue_and_request_scoped_events(client: TestClient) -> None:
    _, headers = create_session(client)
    created = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "operator-compact-request"},
        json={"utterance": "Tìm trạm phù hợp"},
    ).json()

    queue = client.get(
        "/api/product/v2/operator/requests",
        params={"compact": "true", "limit": 1},
    )
    assert queue.status_code == 200
    assert queue.json()["requests"] == [
        {
            "request_id": created["request_id"],
            "status": "OPTIMIZING",
            "utterance": "Tìm trạm phù hợp",
            "version": 2,
            "created_at": created["created_at"],
            "updated_at": queue.json()["requests"][0]["updated_at"],
            "offer_count": 0,
            "selected_station_id": None,
            "energy_deadline_at": None,
            "required_energy_kwh": None,
            "connector_type": None,
                "optimization_status": "QUEUED",
                "reservation_status": None,
                "hold_until": None,
                "charging_status": None,
                "charging_eta": None,
                "charging_source": None,
            }
    ]
    events = client.get(
        "/api/product/v2/operator/events",
        params={"request_id": created["request_id"]},
    ).json()["events"]
    assert {event["request_id"] for event in events} == {created["request_id"]}


def test_driver_conversation_is_multi_turn_and_survives_request_reload(client: TestClient) -> None:
    _, headers = create_session(client)
    initial_text = "Xe của tôi là VF 8 Plus, pin hiện tại 15%, muốn sạc lên 80%."
    created = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "persisted-conversation-request"},
        json={"utterance": initial_text},
    ).json()
    first = client.post(
        f"/api/product/v2/driver/requests/{created['request_id']}/conversation",
        headers=headers,
        json={"utterance": initial_text},
    )
    assert first.status_code == 200
    assert first.json()["assistant"]["missing_fields"] == ["deadline", "location"]
    assert [turn["role"] for turn in first.json()["request"]["projection"]["conversation"]] == [
        "driver",
        "assistant",
    ]

    second = client.post(
        f"/api/product/v2/driver/requests/{created['request_id']}/conversation",
        headers=headers,
        json={"utterance": "Tôi cần sạc xong trước 22:30 hôm nay."},
    )
    assert second.status_code == 200
    assert second.json()["assistant"]["missing_fields"] == ["location"]
    reloaded = client.get(
        f"/api/product/v2/driver/requests/{created['request_id']}",
        headers=headers,
    ).json()
    assert [turn["role"] for turn in reloaded["projection"]["conversation"]] == [
        "driver",
        "assistant",
        "driver",
        "assistant",
    ]
    assert reloaded["projection"]["conversation_context"]["facts"]["deadline"] == "22:30"


def test_conversation_draft_defers_optimization_until_location_confirmation(client: TestClient) -> None:
    _, headers = create_session(client)
    created = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "deferred-conversation-request"},
        json={
            "utterance": "Xe tôi là VF 8 Plus, pin 15%, muốn lên 80%.",
            "defer_optimization": True,
        },
    )
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "CLARIFICATION_REQUIRED"
    assert "optimization" not in body["projection"]
    events = client.get(
        "/api/product/v2/operator/events",
        params={"request_id": body["request_id"]},
    ).json()["events"]
    assert [event["event_type"] for event in events] == ["REQUEST_SUBMITTED"]


def test_operator_assistant_history_is_persisted_on_selected_request(client: TestClient) -> None:
    _, headers = create_session(client)
    created = client.post(
        "/api/product/v2/driver/requests",
        headers={**headers, "Idempotency-Key": "operator-assistant-request"},
        json={"utterance": "Cần sạc 20 kWh trước 22:00", "defer_optimization": True},
    ).json()

    response = client.post(
        f"/api/product/v2/operator/requests/{created['request_id']}/assistant",
        json={"utterance": "Tóm tắt yêu cầu này"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["assistant"]["mode"] == "GROUNDED_READ_ONLY"
    assert [item["role"] for item in payload["request"]["projection"]["operator_conversation"]] == [
        "operator",
        "assistant",
    ]
    reloaded = client.get(f"/api/product/v2/operator/requests/{created['request_id']}").json()
    assert reloaded["projection"]["operator_conversation"] == payload["request"]["projection"]["operator_conversation"]

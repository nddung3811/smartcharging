from types import SimpleNamespace

import pytest

from src.api.routes.system import ChatRequest, _message_graph_input


@pytest.mark.asyncio
async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_chat_requires_authentication(client):
    response = await client.post("/api/v1/chat", json={"message": ""})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_chat_stream_requires_authentication(client):
    response = await client.post(
        "/api/v1/chat/stream", json={"message": "Xin chào"}
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_agent_status(client):
    response = await client.get("/api/v1/status")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_verified_explanation_requires_authentication(client):
    response = await client.get(
        f"/api/v1/verified-decisions/offers/{'0' * 8}-{'0' * 4}-{'0' * 4}-{'0' * 4}-{'0' * 12}/explanation"
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_strategy_comparison_requires_authentication(client):
    response = await client.get(
        f"/api/v1/verified-decisions/requests/{'0' * 8}-{'0' * 4}-{'0' * 4}-{'0' * 4}-{'0' * 12}/strategy-comparison"
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_legacy_scheduling_mutation_routes_are_not_registered(client) -> None:
    identifier = "00000000-0000-0000-0000-000000000000"

    responses = (
        await client.post(f"/api/v1/charging-requests/{identifier}/optimize"),
        await client.post(
            f"/api/v1/charging-schedules/{identifier}/confirm",
            json={"station_id": None},
        ),
        await client.post("/api/v1/optimization/run"),
    )

    assert [response.status_code for response in responses] == [404, 404, 404]


@pytest.mark.asyncio
async def test_legacy_file_transcription_route_is_not_registered(client) -> None:
    response = await client.post("/api/v1/chat/transcribe")

    assert response.status_code == 404


def test_chat_location_accepts_map_point_without_accuracy():
    payload = ChatRequest.model_validate(
        {
            "message": "Tìm trạm phù hợp để sạc xe",
            "current_location": {
                "latitude": 20.998,
                "longitude": 105.812,
                "accuracy_m": None,
                "observed_at": "2026-08-15T17:00:00Z",
            },
            "max_search_radius_km": 10,
        }
    )

    assert payload.current_location is not None
    assert payload.current_location.accuracy_m is None


def test_chat_input_does_not_erase_optional_checkpoint_context() -> None:
    payload = ChatRequest(message="sạc tại trạm này")
    current_user = SimpleNamespace(
        id="resident-id",
        role=SimpleNamespace(value="resident"),
    )

    graph_input = _message_graph_input(payload, current_user)

    assert "preferred_station_id" not in graph_input
    assert "selected_vehicle_id" not in graph_input
    assert "max_search_radius_km" not in graph_input
    assert "current_location" not in graph_input


def test_chat_input_clears_old_location_when_permission_is_denied() -> None:
    payload = ChatRequest(
        message="tìm trạm quanh đây",
        location_permission_denied=True,
    )
    current_user = SimpleNamespace(
        id="resident-id",
        role=SimpleNamespace(value="resident"),
    )

    graph_input = _message_graph_input(payload, current_user)

    assert graph_input["current_location"] is None

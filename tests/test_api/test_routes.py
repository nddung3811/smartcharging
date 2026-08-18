import pytest

from src.api.routes.system import ChatRequest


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

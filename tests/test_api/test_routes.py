import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.api.errors import (
    INTERNAL_ERROR_MESSAGE,
    INTERNAL_INVARIANT_MESSAGE,
    INVALID_INPUT_MESSAGE,
    install_exception_handlers,
)
from src.application.errors import ApplicationInputError, ApplicationInvariantError

pytestmark = pytest.mark.asyncio


def _create_error_test_app() -> FastAPI:
    """Create isolated test-only routes for HTTP error-handler coverage."""

    app = FastAPI()
    install_exception_handlers(app)

    @app.get("/validation")
    def validation(count: int) -> dict[str, int]:
        return {"count": count}

    @app.get("/input-error")
    def input_error() -> None:
        raise ApplicationInputError("test-only input detail")

    @app.get("/invariant-error")
    def invariant_error() -> None:
        raise ApplicationInvariantError("test-only invariant detail")

    @app.get("/unexpected-error")
    def unexpected_error() -> None:
        raise RuntimeError("test-only unexpected detail")

    return app


@pytest_asyncio.fixture
async def error_client():
    """HTTP client for routes that are never mounted in the production app."""

    transport = ASGITransport(app=_create_error_test_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_reports_local_database_and_optional_dependencies(client, tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'ready.db').as_posix()}")
    monkeypatch.delenv("P036_OSRM_BASE_URL", raising=False)
    monkeypatch.delenv("P036_GEOCODER_BASE_URL", raising=False)

    response = await client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "dependencies": {
            "configuration": {"status": "ok", "required": True},
            "database": {"status": "ok", "required": True},
            "worker": {"status": "error", "required": False},
            "scheduler": {"status": "error", "required": False},
            "routing": {"status": "disabled", "required": False},
            "geocoder": {"status": "disabled", "required": False},
            "llm": {"status": "disabled", "required": False},
        },
    }


async def test_starter_chat_endpoint_is_not_mounted(client):
    response = await client.post("/api/v1/chat", json={"message": "ignored"})
    assert response.status_code == 404


async def test_starter_status_endpoint_is_not_mounted(client):
    response = await client.get("/api/v1/status")
    assert response.status_code == 404


async def test_production_openapi_has_only_explicit_health_response_schema(client):
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()

    assert "/api/v1/chat" not in schema["paths"]
    assert "/api/v1/status" not in schema["paths"]
    assert "/validation" not in schema["paths"]
    assert "/input-error" not in schema["paths"]
    assert "/invariant-error" not in schema["paths"]
    assert "/unexpected-error" not in schema["paths"]
    health_response = schema["paths"]["/health"]["get"]["responses"]["200"]
    assert health_response["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/HealthResponse"}
    assert schema["components"]["schemas"]["HealthResponse"]["properties"]["status"] == {
        "type": "string",
        "const": "ok",
        "title": "Status",
    }


async def test_openapi_has_exact_approved_m2_route_surface(client):
    schema = (await client.get("/openapi.json")).json()

    assert set(schema["paths"]) == {
        "/health",
        "/ready",
        "/api/v1/scenarios/run",
        "/api/v1/scenarios/compare",
        "/api/v1/recommendations",
    }


async def test_request_validation_error_uses_public_error_envelope(error_client):
    response = await error_client.get("/validation", params={"count": "not-an-int"})

    assert response.status_code == 422
    assert response.json() == {"error": {"code": "INVALID_INPUT", "message": INVALID_INPUT_MESSAGE}}


async def test_application_input_error_uses_public_error_envelope(error_client):
    response = await error_client.get("/input-error")

    assert response.status_code == 422
    assert response.json() == {"error": {"code": "INVALID_INPUT", "message": INVALID_INPUT_MESSAGE}}


async def test_application_invariant_error_is_non_leaking(error_client):
    response = await error_client.get("/invariant-error")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "INTERNAL_INVARIANT_ERROR",
            "message": INTERNAL_INVARIANT_MESSAGE,
        }
    }
    assert "test-only invariant detail" not in response.text


async def test_unexpected_error_is_non_leaking(error_client):
    response = await error_client.get("/unexpected-error")

    assert response.status_code == 500
    assert response.json() == {"error": {"code": "INTERNAL_ERROR", "message": INTERNAL_ERROR_MESSAGE}}
    assert "test-only unexpected detail" not in response.text

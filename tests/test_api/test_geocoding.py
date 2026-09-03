from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from src.api.deps import get_current_user
from src.api.main import create_application
from src.api.routes import geocoding as geocoding_routes
from src.services.geocoding import (
    GeocodedLocation,
    GeocodingProviderUnavailableError,
)


@pytest.fixture
def application() -> Any:
    app = create_application()

    async def current_user() -> Any:
        return SimpleNamespace(id="resident-1")

    app.dependency_overrides[get_current_user] = current_user
    return app


@pytest.mark.asyncio
async def test_forward_geocoding_returns_a_confirmation_candidate(
    application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Service:
        async def forward(self, query: str, **kwargs: Any) -> GeocodedLocation:
            assert query == "số 10 ngách 5 ngõ 22 Lương Khánh Thiện"
            assert kwargs["raise_on_provider_unavailable"] is True
            return GeocodedLocation(
                latitude=Decimal("20.981"),
                longitude=Decimal("105.845"),
                display_name="10 ngách 5 ngõ 22 Lương Khánh Thiện, Hà Nội",
            )

    monkeypatch.setattr(geocoding_routes, "GeocodingService", Service)
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/geocoding/forward",
            json={"query": "số 10 ngách 5 ngõ 22 Lương Khánh Thiện"},
        )

    assert response.status_code == 200
    assert response.json()["result"] == {
        "latitude": "20.981",
        "longitude": "105.845",
        "label": "10 ngách 5 ngõ 22 Lương Khánh Thiện, Hà Nội",
    }


@pytest.mark.asyncio
async def test_forward_geocoding_returns_null_when_no_result(
    application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Service:
        async def forward(self, query: str, **kwargs: Any) -> None:
            del query, kwargs
            return None

    monkeypatch.setattr(geocoding_routes, "GeocodingService", Service)
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        response = await client.post("/api/v1/geocoding/forward", json={"query": "ngõ không tồn tại"})

    assert response.status_code == 200
    assert response.json() == {"result": None}


@pytest.mark.asyncio
async def test_forward_geocoding_returns_structured_provider_unavailable_error(
    application: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Service:
        async def forward(self, query: str, **kwargs: Any) -> None:
            del query, kwargs
            raise GeocodingProviderUnavailableError(
                "Dịch vụ tìm địa chỉ tạm thời không khả dụng. Hãy thử lại hoặc dùng vị trí hiện tại.",
                detail_code="geocoding_provider_unavailable",
            )

    monkeypatch.setattr(geocoding_routes, "GeocodingService", Service)
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        response = await client.post("/api/v1/geocoding/forward", json={"query": "Hoàng Mai"})

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Dịch vụ tìm địa chỉ tạm thời không khả dụng. Hãy thử lại hoặc dùng vị trí hiện tại.",
        "code": "geocoding_provider_unavailable",
        "detail_code": "geocoding_provider_unavailable",
    }


@pytest.mark.asyncio
async def test_forward_geocoding_requires_authentication() -> None:
    application = create_application()
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        response = await client.post("/api/v1/geocoding/forward", json={"query": "Hoàng Mai"})

    assert response.status_code == 401

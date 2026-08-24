from fastapi.testclient import TestClient

from src.product.http_hardening import HttpHardeningMiddleware
from src.product.main import app


def test_every_response_has_a_valid_or_preserved_correlation_id() -> None:
    with TestClient(app) as client:
        generated = client.get("/health")
        preserved = client.get("/health", headers={"X-Request-ID": "demo-request-123"})

    assert generated.headers["X-Request-ID"]
    assert preserved.headers["X-Request-ID"] == "demo-request-123"


def test_oversized_body_is_rejected_before_schema_parsing() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/product/v2/operator/session",
            content=b"x" * 65_537,
            headers={"Content-Type": "application/json"},
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_rate_window_is_bounded_without_sleeping() -> None:
    middleware = HttpHardeningMiddleware(app)

    assert middleware._allowed(("client", "login"), count=2, window_seconds=60, now=100.0)
    assert middleware._allowed(("client", "login"), count=2, window_seconds=60, now=101.0)
    assert not middleware._allowed(("client", "login"), count=2, window_seconds=60, now=102.0)
    assert middleware._allowed(("client", "login"), count=2, window_seconds=60, now=161.0)


def test_metrics_use_bounded_route_groups() -> None:
    with TestClient(app) as client:
        client.get("/health")
        response = client.get("/metrics")

    assert response.status_code == 200
    assert 'p036_http_requests_total{route="health",status="2xx"}' in response.text
    assert "product_requests" not in response.text

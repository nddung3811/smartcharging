from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import src.api.routes.product_v2 as product_v2_routes
from src.product.main import app
from src.product.operator_auth import InvalidOperatorTokenError, OperatorTokenSigner
from src.product.persistence import DurableRequestService, database_from_url


def test_operator_token_is_signed_and_expires() -> None:
    signer = OperatorTokenSigner.from_text("test-operator-signing-secret-at-least-32-bytes", ttl_seconds=300)
    token = signer.sign(now=1_000)

    signer.verify(token, now=1_299)
    with pytest.raises(InvalidOperatorTokenError):
        signer.verify(token, now=1_300)
    with pytest.raises(InvalidOperatorTokenError):
        signer.verify(token + "tampered", now=1_001)


def test_operator_api_requires_login_when_auth_is_enabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database = database_from_url(f"sqlite:///{(tmp_path / 'operator-auth.db').as_posix()}", app_env="test")
    database.create_schema_for_test()
    monkeypatch.setattr(product_v2_routes, "durable_request_service", lambda: DurableRequestService(database))
    monkeypatch.setenv("P036_OPERATOR_AUTH_ENABLED", "true")
    monkeypatch.setenv("P036_OPERATOR_PASSWORD", "test-operator-password")
    monkeypatch.setenv("P036_SESSION_SIGNING_KEY", "test-operator-signing-secret-at-least-32-bytes")

    with TestClient(app) as client:
        assert client.get("/api/product/v2/operator/requests").status_code == 401
        assert client.post("/api/product/v2/operator/session", json={"password": "wrong"}).status_code == 401

        login = client.post("/api/product/v2/operator/session", json={"password": "test-operator-password"})
        assert login.status_code == 200
        response = client.get(
            "/api/product/v2/operator/requests",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )

    assert response.status_code == 200
    assert response.json() == {"requests": []}

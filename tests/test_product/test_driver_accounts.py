from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import src.api.routes.product_v2 as product_v2_routes
from src.product.main import app
from src.product.persistence import DurableRequestService, database_from_url
from src.product.persistence.accounts import AccountConflictError, AccountService, verify_password
from src.product.session_tokens import AnonymousSessionSigner, DriverAccountSessionSigner, InvalidSessionTokenError


def test_driver_account_token_is_scoped_and_expires() -> None:
    signer = DriverAccountSessionSigner.from_text("test-session-signing-key-with-at-least-32-bytes", ttl_seconds=300)
    session_id = "11111111-1111-1111-1111-111111111111"
    token = signer.sign(session_id, now=1_000)
    assert signer.verify(token, now=1_299) == session_id
    with pytest.raises(InvalidSessionTokenError):
        signer.verify(token, now=1_300)


def test_driver_account_password_is_hashed_and_login_reuses_durable_session(tmp_path: Path) -> None:
    database = database_from_url(f"sqlite:///{(tmp_path / 'accounts.db').as_posix()}", app_env="test")
    database.create_schema_for_test()
    service = AccountService(database)

    created = service.register_driver(email=" Driver@Example.com ", display_name="  Nguyễn An  ", password="correct-horse-123")
    authenticated = service.authenticate_driver(email="driver@example.com", password="correct-horse-123")

    assert authenticated == created
    assert service.driver_for_session(created.driver_session_id) == created
    with database.transaction() as session:
        stored_hash = session.execute(text("select password_hash from user_accounts")).scalar_one()
    assert "correct-horse-123" not in stored_hash
    assert verify_password("correct-horse-123", stored_hash)

    with pytest.raises(AccountConflictError):
        service.register_driver(email="DRIVER@example.com", display_name="Người khác", password="another-password-123")


def test_driver_registration_login_and_cross_account_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database = database_from_url(f"sqlite:///{(tmp_path / 'auth-api.db').as_posix()}", app_env="test")
    database.create_schema_for_test()
    durable = DurableRequestService(database)
    signer = AnonymousSessionSigner.from_text("test-session-signing-key-with-at-least-32-bytes")
    monkeypatch.setattr(product_v2_routes, "durable_request_service", lambda: durable)
    monkeypatch.setattr(product_v2_routes, "anonymous_session_signer", lambda: signer)
    legacy_session_id = durable.create_driver_session()
    legacy_request = durable.create_request(
        driver_session_id=legacy_session_id,
        utterance="Yêu cầu cũ cần được giữ",
        idempotency_key="legacy-account-request",
    )
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("P036_ALLOW_ANONYMOUS_DRIVER", "false")

    with TestClient(app) as client:
        assert client.post("/api/product/v2/driver/sessions").status_code == 403
        claimed = client.post(
            "/api/product/v2/driver/accounts",
            json={
                "email": "legacy@example.com",
                "display_name": "Tài xế Cũ",
                "password": "legacy-driver-password",
                "legacy_session_id": legacy_session_id,
                "legacy_session_token": signer.sign(legacy_session_id),
            },
        )
        assert claimed.status_code == 201
        claimed_history = client.get(
            "/api/product/v2/driver/requests",
            headers={"Authorization": f"Bearer {claimed.json()['session_token']}"},
        )
        assert [item["request_id"] for item in claimed_history.json()["requests"]] == [legacy_request["request_id"]]
        first = client.post(
            "/api/product/v2/driver/accounts",
            json={"email": "first@example.com", "display_name": "Tài xế Một", "password": "driver-password-one"},
        )
        second = client.post(
            "/api/product/v2/driver/accounts",
            json={"email": "second@example.com", "display_name": "Tài xế Hai", "password": "driver-password-two"},
        )
        assert first.status_code == 201
        assert second.status_code == 201
        assert client.post(
            "/api/product/v2/driver/session",
            json={"email": "first@example.com", "password": "wrong-password"},
        ).status_code == 401

        login = client.post(
            "/api/product/v2/driver/session",
            json={"email": "FIRST@example.com", "password": "driver-password-one"},
        )
        assert login.status_code == 200
        assert login.json()["session_id"] == first.json()["session_id"]
        first_headers = {
            "Authorization": f"Bearer {login.json()['session_token']}",
            "X-Driver-Session": login.json()["session_id"],
            "Idempotency-Key": "account-create-one",
        }
        created_request = client.post(
            "/api/product/v2/driver/requests",
            headers=first_headers,
            json={"utterance": "Yêu cầu riêng của tài xế một"},
        )
        assert created_request.status_code == 201
        assert client.get(
            "/api/product/v2/driver/me",
            headers={"Authorization": first_headers["Authorization"]},
        ).json()["display_name"] == "Tài xế Một"

        second_headers = {"Authorization": f"Bearer {second.json()['session_token']}"}
        assert client.get(
            f"/api/product/v2/driver/requests/{created_request.json()['request_id']}",
            headers=second_headers,
        ).status_code == 404

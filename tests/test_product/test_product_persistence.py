from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from src.product.persistence import DurableRequestService, ProductRepository, database_from_url
from src.product.persistence.repositories import ConcurrentWriteError, IdempotencyConflictError
from src.product.persistence.service import _iso_utc


def sqlite_url(path: Path) -> str:
    return f"sqlite:///{path.as_posix()}"


def test_api_datetime_serialization_is_unambiguous_utc() -> None:
    assert _iso_utc(datetime(2026, 8, 24, 5, 19)) == "2026-08-24T05:19:00Z"
    assert _iso_utc(datetime(2026, 8, 24, 12, 19, tzinfo=timezone(timedelta(hours=7)))) == "2026-08-24T05:19:00Z"


def test_two_requests_survive_database_recreation(tmp_path: Path) -> None:
    database_path = tmp_path / "product.db"
    first_database = database_from_url(sqlite_url(database_path), app_env="test")
    first_database.create_schema_for_test()

    with first_database.transaction() as session:
        repository = ProductRepository(session)
        repository.create_request(
            request_id="req-one",
            driver_session_id="driver-one",
            utterance="Sạc trước 21:00",
        )
        repository.create_request(
            request_id="req-two",
            driver_session_id="driver-one",
            utterance="Sạc trước 22:00",
        )
        repository.append_turn("req-one", role="driver", content="Xin tìm trạm phù hợp")
        repository.append_event(
            event_id="evt-one",
            request_id="req-one",
            event_type="REQUEST_SUBMITTED",
            source="DRIVER",
            payload={"status": "REQUESTED"},
        )
    first_database.engine.dispose()

    restarted_database = database_from_url(sqlite_url(database_path), app_env="test")
    with restarted_database.transaction() as session:
        records = ProductRepository(session).list_requests(driver_session_id="driver-one")
        assert [record.request_id for record in records] == ["req-one", "req-two"]
        assert ProductRepository(session).list_events()[0].event_id == "evt-one"


def test_two_service_instances_share_state_and_create_is_idempotent(tmp_path: Path) -> None:
    database_url = sqlite_url(tmp_path / "shared.db")
    setup_database = database_from_url(database_url, app_env="test")
    setup_database.create_schema_for_test()
    first_process = DurableRequestService(database_from_url(database_url, app_env="test"))
    second_process = DurableRequestService(database_from_url(database_url, app_env="test"))

    first = first_process.create_request(
        driver_session_id="driver-one",
        utterance="Tìm trạm trước 21:00",
        idempotency_key="create-one",
    )
    repeated = second_process.create_request(
        driver_session_id="driver-one",
        utterance="Tìm trạm trước 21:00",
        idempotency_key="create-one",
    )
    second = second_process.create_request(
        driver_session_id="driver-one",
        utterance="Tìm trạm trước 22:00",
        idempotency_key="create-two",
    )

    assert repeated["request_id"] == first["request_id"]
    assert second["request_id"] != first["request_id"]
    assert {item["request_id"] for item in first_process.list_requests(driver_session_id="driver-one")} == {
        first["request_id"],
        second["request_id"],
    }


def test_request_update_uses_optimistic_version(tmp_path: Path) -> None:
    database = database_from_url(sqlite_url(tmp_path / "concurrency.db"), app_env="test")
    database.create_schema_for_test()
    with database.transaction() as session:
        ProductRepository(session).create_request(
            request_id="req-versioned",
            driver_session_id="driver-one",
            utterance="Cần sạc",
        )

    with database.transaction() as session:
        updated = ProductRepository(session).update_request(
            "req-versioned",
            expected_version=1,
            status="OPTIMIZING",
            projection={"progress": 25},
        )
        assert updated.version == 2

    with database.transaction() as session:
        with pytest.raises(ConcurrentWriteError, match="stale request version"):
            ProductRepository(session).update_request(
                "req-versioned",
                expected_version=1,
                status="READY",
                projection={"progress": 100},
            )


def test_idempotency_replays_same_response_and_rejects_different_payload(tmp_path: Path) -> None:
    database = database_from_url(sqlite_url(tmp_path / "idempotency.db"), app_env="test")
    database.create_schema_for_test()
    with database.transaction() as session:
        repository = ProductRepository(session)
        first = repository.remember_idempotent_response(
            scope="create-request:driver-one",
            idempotency_key="key-one",
            request_fingerprint="fingerprint-one",
            response_payload={"request_id": "req-one"},
        )
        repeated = repository.remember_idempotent_response(
            scope="create-request:driver-one",
            idempotency_key="key-one",
            request_fingerprint="fingerprint-one",
            response_payload={"request_id": "ignored"},
        )
        assert repeated == first
        with pytest.raises(IdempotencyConflictError):
            repository.remember_idempotent_response(
                scope="create-request:driver-one",
                idempotency_key="key-one",
                request_fingerprint="different",
                response_payload={"request_id": "req-two"},
            )


def test_demo_reset_is_scoped_to_driver_session(tmp_path: Path) -> None:
    database = database_from_url(sqlite_url(tmp_path / "reset.db"), app_env="test")
    database.create_schema_for_test()
    with database.transaction() as session:
        repository = ProductRepository(session)
        repository.create_request(request_id="req-one", driver_session_id="driver-one", utterance="one")
        repository.create_request(request_id="req-two", driver_session_id="driver-two", utterance="two")
        assert repository.reset_demo_scope("driver-one") == 1
    with database.transaction() as session:
        assert [item.request_id for item in ProductRepository(session).list_requests()] == ["req-two"]


def test_sqlite_is_rejected_for_production() -> None:
    with pytest.raises(ValueError, match="SQLite is not supported"):
        database_from_url("sqlite:///production.db", app_env="production")


def test_alembic_upgrade_and_downgrade_on_disposable_database(tmp_path: Path) -> None:
    database_path = tmp_path / "migration.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", sqlite_url(database_path))

    command.upgrade(config, "head")
    database = database_from_url(sqlite_url(database_path), app_env="test")
    assert {
        "driver_sessions",
        "product_requests",
        "conversation_turns",
        "product_events",
        "idempotency_records",
        "station_catalog_snapshots",
        "station_catalog",
        "optimization_jobs",
        "optimization_runs",
        "recommendation_offers",
        "policy_run_results",
        "service_heartbeats",
        "user_accounts",
        "reservations",
        "charging_sessions",
        "charging_observations",
        "user_notifications",
        "outbox_events",
    }.issubset(set(inspect(database.engine).get_table_names()))
    database.engine.dispose()

    command.downgrade(config, "base")
    downgraded = database_from_url(sqlite_url(database_path), app_env="test")
    assert "product_requests" not in inspect(downgraded.engine).get_table_names()

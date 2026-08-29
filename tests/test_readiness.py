from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.api.routes import health as health_routes


class FakeReadinessSession:
    def __init__(
        self,
        counts: list[int] | None = None,
        error: SQLAlchemyError | None = None,
    ) -> None:
        self.counts = list(counts or [])
        self.error = error
        self.statements: list[Any] = []

    async def __aenter__(self) -> FakeReadinessSession:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    async def scalar(self, statement: Any) -> int:
        self.statements.append(statement)
        if self.error is not None:
            raise self.error
        if not self.counts:
            raise AssertionError(f"Unexpected readiness query: {statement}")
        return self.counts.pop(0)


def _patch_session(
    monkeypatch: pytest.MonkeyPatch,
    session: FakeReadinessSession,
) -> None:
    monkeypatch.setattr(health_routes, "AsyncSessionLocal", lambda: session)


@pytest.mark.asyncio
async def test_readiness_reports_database_unavailable_without_technical_error(
    client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_session(
        monkeypatch,
        FakeReadinessSession(error=SQLAlchemyError("connection detail must not leak")),
    )

    response = await client.get("/readiness")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "reason_code": "database_unavailable",
        "message": "Database is unavailable.",
        "operational_station_count": 0,
        "connector_count": 0,
        "verified_supported_connector_count": 0,
    }
    assert "connection detail" not in response.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("counts", "reason_code", "expected_counts"),
    [
        ([0], "no_operational_station", (0, 0, 0)),
        ([1, 0], "no_connector", (1, 0, 0)),
        ([1, 2, 0], "no_verified_engine_supported_connector", (1, 2, 0)),
        ([1, 2, 2], "ready", (1, 2, 2)),
    ],
    ids=[
        "fresh-migration-only",
        "operational-station-without-connector",
        "unsupported-connectors-only",
        "fresh-schema-plus-demo-seed",
    ],
)
async def test_readiness_reason_codes(
    client: Any,
    monkeypatch: pytest.MonkeyPatch,
    counts: list[int],
    reason_code: str,
    expected_counts: tuple[int, int, int],
) -> None:
    session = FakeReadinessSession(counts)
    _patch_session(monkeypatch, session)

    response = await client.get("/readiness")

    assert response.status_code == (200 if reason_code == "ready" else 503)
    payload = response.json()
    assert payload["status"] == ("ready" if reason_code == "ready" else "not_ready")
    assert payload["reason_code"] == reason_code
    assert (
        payload["operational_station_count"],
        payload["connector_count"],
        payload["verified_supported_connector_count"],
    ) == expected_counts
    if len(session.statements) == 3:
        supported_sql = str(session.statements[-1])
        supported_params = {
            item
            for value in session.statements[-1].compile().params.values()
            for item in (value if isinstance(value, list) else [value])
        }
        assert "charger_connectors.connector_type IN" in supported_sql
        assert {"ccs2", "chademo"} <= supported_params
        assert "type_2" not in supported_params


@pytest.mark.asyncio
async def test_health_remains_liveness_when_business_readiness_fails(
    client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_session(
        monkeypatch,
        FakeReadinessSession(error=SQLAlchemyError("database unavailable")),
    )

    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"

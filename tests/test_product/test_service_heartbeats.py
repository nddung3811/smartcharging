from datetime import UTC, datetime, timedelta
from pathlib import Path

from src.api.routes.health import _heartbeat_status, _probe
from src.product.persistence import database_from_url, record_service_heartbeat


def test_service_heartbeat_is_shared_and_staleness_is_truthful(tmp_path: Path) -> None:
    database_url = f"sqlite:///{(tmp_path / 'heartbeat.db').as_posix()}"
    writer = database_from_url(database_url, app_env="test")
    writer.create_schema_for_test()
    reader = database_from_url(database_url, app_env="test")
    now = datetime(2026, 8, 24, 12, 0, tzinfo=UTC)

    assert _heartbeat_status(reader, "optimization_worker", now=now) == "error"
    record_service_heartbeat(
        writer,
        service_id="worker-a",
        service_kind="optimization_worker",
        now=now - timedelta(seconds=44),
    )
    assert _heartbeat_status(reader, "optimization_worker", now=now) == "ok"
    assert _heartbeat_status(reader, "optimization_worker", now=now + timedelta(seconds=2)) == "error"

    record_service_heartbeat(
        writer,
        service_id="worker-a",
        service_kind="optimization_worker",
        now=now + timedelta(seconds=2),
    )
    assert _heartbeat_status(reader, "optimization_worker", now=now + timedelta(seconds=2)) == "ok"


def test_dependency_probe_reports_timeout_without_fabricating_health(monkeypatch) -> None:
    def timeout(*args, **kwargs):
        del args, kwargs
        raise TimeoutError

    monkeypatch.setattr("src.api.routes.health.urlopen", timeout)

    assert _probe("http://private-routing.invalid/health") == "error"

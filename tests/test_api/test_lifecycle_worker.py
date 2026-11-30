import asyncio
import os
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import src.api.lifespan as lifecycle


class WorkerSession:
    def __init__(self, acquired):
        self.scalar = AsyncMock(return_value=acquired)
        self.in_transaction = False
        self.transaction_exit = None

    @asynccontextmanager
    async def begin(self):
        self.in_transaction = True
        try:
            yield
        except BaseException as error:
            self.transaction_exit = type(error)
            raise
        else:
            self.transaction_exit = "commit"
        finally:
            self.in_transaction = False


def configure_cycle(monkeypatch, acquired=True):
    session = WorkerSession(acquired)

    @asynccontextmanager
    async def session_factory():
        yield session

    monkeypatch.setattr(lifecycle, "AsyncSessionLocal", session_factory)

    async def operation(*args, **kwargs):
        assert session.in_transaction
        return 0

    service = SimpleNamespace(
        expire_proposals=AsyncMock(side_effect=operation),
        expire_orphaned_requests=AsyncMock(side_effect=operation),
        expire_pending=AsyncMock(side_effect=operation),
        expire_missed_confirmed_schedules=AsyncMock(side_effect=operation),
        activate_due_scheduled_sessions=AsyncMock(side_effect=operation),
        sessions=SimpleNamespace(list_by_statuses=AsyncMock(return_value=[])),
        process=AsyncMock(side_effect=operation),
    )
    for name in (
        "ChargingSessionService",
        "ChargingScheduleService",
        "ApprovalRequestService",
        "StationOverloadService",
        "ProactiveNotificationService",
    ):
        monkeypatch.setattr(lifecycle, name, Mock(return_value=service))
    return session, service


@pytest.mark.asyncio
async def test_worker_skips_service_work_when_another_transaction_owns_lock(monkeypatch):
    session, service = configure_cycle(monkeypatch, acquired=False)
    assert await lifecycle._run_scheduled_session_cycle(None, None) is False
    lifecycle.ChargingSessionService.assert_not_called()
    service.process.assert_not_awaited()
    query = session.scalar.await_args.args[0]
    assert "pg_try_advisory_xact_lock" in str(query)
    assert lifecycle.LIFECYCLE_LOCK_KEY in query.compile().params.values()
    assert session.transaction_exit == "commit"


@pytest.mark.asyncio
async def test_worker_cycle_keeps_all_operations_inside_lock_transaction(monkeypatch):
    session, service = configure_cycle(monkeypatch)
    assert await lifecycle._run_scheduled_session_cycle(None, None) is True
    service.expire_proposals.assert_awaited_once()
    service.expire_orphaned_requests.assert_awaited_once()
    service.expire_pending.assert_awaited_once()
    service.expire_missed_confirmed_schedules.assert_awaited_once()
    service.activate_due_scheduled_sessions.assert_awaited_once()
    service.process.assert_awaited_once()
    assert session.transaction_exit == "commit"
    assert not session.in_transaction


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError("cycle failed"), asyncio.CancelledError()])
async def test_failed_or_cancelled_worker_cycle_rolls_back_lock_transaction(monkeypatch, error):
    session, service = configure_cycle(monkeypatch)
    service.expire_proposals.side_effect = error
    with pytest.raises(type(error)):
        await lifecycle._run_scheduled_session_cycle(None, None)
    assert session.transaction_exit is type(error)
    assert not session.in_transaction
    service.process.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_waits_between_cycles_when_another_replica_holds_lock(monkeypatch):
    cycle = AsyncMock(return_value=False)
    sleep = AsyncMock(side_effect=asyncio.CancelledError)
    monkeypatch.setattr(lifecycle, "_run_scheduled_session_cycle", cycle)
    monkeypatch.setattr(lifecycle.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await lifecycle._scheduled_session_worker(None, None)
    cycle.assert_awaited_once()
    sleep.assert_awaited_once_with(5)


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.getenv("P036_TEST_MIGRATED_DATABASE") != "1",
    reason="requires the isolated migrated PostgreSQL test database",
)
@pytest.mark.parametrize("cancel_first", [False, True])
async def test_postgresql_worker_cycles_exclude_competitors_and_release_lock(
    monkeypatch, cancel_first
):
    entered = asyncio.Event()
    release = asyncio.Event()

    async def pause_first_cycle(moment):
        entered.set()
        await release.wait()

    service = SimpleNamespace(
        expire_proposals=AsyncMock(side_effect=pause_first_cycle),
        expire_orphaned_requests=AsyncMock(),
        expire_pending=AsyncMock(),
        expire_missed_confirmed_schedules=AsyncMock(),
        activate_due_scheduled_sessions=AsyncMock(),
        sessions=SimpleNamespace(list_by_statuses=AsyncMock(return_value=[])),
        process=AsyncMock(),
    )
    for name in (
        "ChargingSessionService",
        "ChargingScheduleService",
        "ApprovalRequestService",
        "StationOverloadService",
        "ProactiveNotificationService",
    ):
        monkeypatch.setattr(lifecycle, name, Mock(return_value=service))

    first = asyncio.create_task(lifecycle._run_scheduled_session_cycle(None, None))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        assert not await asyncio.wait_for(
            lifecycle._run_scheduled_session_cycle(None, None), timeout=5
        )
        service.expire_proposals.assert_awaited_once()
        if cancel_first:
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
        else:
            release.set()
            assert await asyncio.wait_for(first, timeout=5)
        service.expire_proposals.side_effect = None
        assert await asyncio.wait_for(
            lifecycle._run_scheduled_session_cycle(None, None), timeout=5
        )
    finally:
        release.set()
        if not first.done():
            first.cancel()
        await asyncio.gather(first, return_exceptions=True)

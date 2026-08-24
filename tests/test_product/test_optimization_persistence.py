from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from src.product.persistence import (
    DurableRequestService,
    OptimizationOutcome,
    OptimizationRepository,
    OptimizationWorker,
    database_from_url,
)
from src.product.persistence.models import (
    OptimizationJobRow,
    OptimizationRunRow,
    PolicyRunResultRow,
    RecommendationOfferRow,
)


def database_for(tmp_path: Path):
    database = database_from_url(f"sqlite:///{(tmp_path / 'optimization.db').as_posix()}", app_env="test")
    database.create_schema_for_test()
    return database


def create_request(service: DurableRequestService, key: str, utterance: str = "Cần sạc trước 21:00") -> dict:
    return service.create_request(
        driver_session_id="driver-one",
        utterance=utterance,
        idempotency_key=key,
    )


def test_request_and_optimization_job_commit_together_and_deduplicate(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    service = DurableRequestService(database)

    first = create_request(service, "request-key-one")
    repeated = create_request(service, "request-key-one")

    assert first == repeated
    assert first["status"] == "OPTIMIZING"
    assert first["optimization"]["status"] == "QUEUED"
    with database.transaction() as session:
        jobs = list(session.scalars(select(OptimizationJobRow)))
        assert len(jobs) == 1
        assert jobs[0].request_id == first["request_id"]


def test_worker_claims_once_and_publishes_durable_offer_projection(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    service = DurableRequestService(database)
    first = create_request(service, "request-key-one")
    second = create_request(service, "request-key-two", "Cần sạc trước 22:00")
    captured: list[dict] = []

    def execute(snapshot: dict, request_id: str) -> OptimizationOutcome:
        captured.append(snapshot)
        return OptimizationOutcome(
            offers=(
                {
                    "offer_id": f"offer:{request_id}",
                    "station_id": "vn-c-hno0024",
                    "status": "VERIFIED_FEASIBLE",
                    "source_version": "snapshot-v1",
                    "completion_at": "2026-08-24T21:00:00+07:00",
                },
            ),
            policy_results=(
                {"policy_id": "P036", "request_denominator": 2, "metrics": {"served": 2}},
                {"policy_id": "FIFO", "request_denominator": 2, "metrics": {"served": 1}},
            ),
            solver_metadata={"executor": "test"},
        )

    worker = OptimizationWorker(database, execute, worker_id="worker-one")
    assert worker.run_once() == first["optimization"]["job_id"]
    assert captured[0]["schema_version"] == "p036-network-snapshot-v1"
    assert [item["request_id"] for item in captured[0]["requests"]] == sorted(
        (first["request_id"], second["request_id"])
    )

    restarted = DurableRequestService(
        database_from_url(f"sqlite:///{(tmp_path / 'optimization.db').as_posix()}", app_env="test")
    )
    persisted = restarted.get_request(first["request_id"])
    assert persisted is not None
    assert persisted["status"] == "OPTIONS_AVAILABLE"
    assert persisted["projection"]["offers"][0]["station_id"] == "vn-c-hno0024"
    with database.transaction() as session:
        assert len(list(session.scalars(select(RecommendationOfferRow)))) == 1
        policies = list(session.scalars(select(PolicyRunResultRow).order_by(PolicyRunResultRow.policy_id)))
        assert {item.network_snapshot_version for item in policies} == {
            persisted["projection"]["optimization"]["network_snapshot_version"]
        }
        assert {item.request_denominator for item in policies} == {2}


def test_two_workers_do_not_claim_the_same_job_sequentially(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    request = create_request(DurableRequestService(database), "request-key-one")
    with database.transaction() as session:
        first = OptimizationRepository(session).claim_next(worker_id="worker-one")
        assert first is not None
        assert first.job_id == request["optimization"]["job_id"]
    with database.transaction() as session:
        assert OptimizationRepository(session).claim_next(worker_id="worker-two") is None


def test_expired_worker_lease_is_reclaimed_without_losing_the_job(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    request = create_request(DurableRequestService(database), "request-key-one")
    claimed_at = datetime(2026, 8, 24, 1, 0, tzinfo=UTC)
    with database.transaction() as session:
        job = session.get(OptimizationJobRow, request["optimization"]["job_id"])
        assert job is not None
        # Keep this recovery test independent from the machine clock. The job's
        # creation path intentionally uses utc_now(), while the lease scenario
        # itself is simulated at the explicit timestamp below.
        job.available_at = claimed_at
        repository = OptimizationRepository(session)
        first = repository.claim_next(worker_id="worker-one", now=claimed_at)
        assert first is not None
        snapshot_version, snapshot = repository.build_network_snapshot()
        repository.start_run(
            first,
            network_snapshot_version=snapshot_version,
            input_snapshot=snapshot,
            objective_version="p036-objective-v1",
        )

    with database.transaction() as session:
        recovered = OptimizationRepository(session).claim_next(
            worker_id="worker-two",
            now=claimed_at + timedelta(minutes=3),
            claim_lease=timedelta(minutes=2),
        )
        assert recovered is not None
        assert recovered.job_id == request["optimization"]["job_id"]
        assert recovered.attempt_count == 2
        run = session.scalar(select(OptimizationRunRow))
        assert run is not None
        assert run.status == "FAILED"
        assert run.solver_metadata == {"error_code": "WORKER_LEASE_EXPIRED"}


def test_location_change_supersedes_older_queued_work(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    service = DurableRequestService(database)
    created = create_request(service, "request-key-one")
    updated = service.set_location(
        driver_session_id="driver-one",
        request_id=created["request_id"],
        expected_version=created["version"],
        idempotency_key="location-key-one",
        location_request={
            "latitude": 21.012,
            "longitude": 105.849,
            "connector_type": "CCS2",
            "required_energy_kwh": 11.2,
            "max_power_kw": 36,
            "energy_deadline_at": "2026-08-25T01:30:00+07:00",
            "candidate_limit": 10,
        },
    )
    with database.transaction() as session:
        jobs = list(session.scalars(select(OptimizationJobRow).order_by(OptimizationJobRow.created_at)))
        assert [job.status for job in jobs] == ["SUPERSEDED", "QUEUED"]
        assert updated["optimization"]["job_id"] == jobs[1].job_id


def test_failed_worker_attempt_is_recorded_and_job_is_retryable(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    request = create_request(DurableRequestService(database), "request-key-one")

    def fail(snapshot: dict, request_id: str) -> OptimizationOutcome:
        del snapshot, request_id
        raise TimeoutError("bounded solver timeout")

    worker = OptimizationWorker(database, fail, worker_id="worker-one", max_attempts=2)
    assert worker.run_once() == request["optimization"]["job_id"]
    with database.transaction() as session:
        job = session.get(OptimizationJobRow, request["optimization"]["job_id"])
        assert job is not None
        assert job.status == "RETRY"
        assert job.attempt_count == 1
        assert job.last_error_code == "TimeoutError"
        run = session.scalar(select(OptimizationRunRow))
        assert run is not None
        assert run.status == "FAILED"
        assert run.solver_metadata == {"error_code": "TimeoutError"}


def test_terminal_worker_failure_is_published_as_truthful_request_state(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    service = DurableRequestService(database)
    request = create_request(service, "request-key-one")

    def fail(snapshot: dict, request_id: str) -> OptimizationOutcome:
        del snapshot, request_id
        raise TimeoutError("routing unavailable")

    OptimizationWorker(database, fail, worker_id="worker-one", max_attempts=1).run_once()
    persisted = service.get_request(request["request_id"])
    assert persisted is not None
    assert persisted["status"] == "OPTIMIZATION_FAILED"
    assert persisted["projection"]["optimization"]["error_code"] == "TimeoutError"
    assert service.list_events(request_id=request["request_id"])[-1]["event_type"] == "OPTIMIZATION_FAILED"


def test_runtime_trigger_supersedes_pending_work_and_is_idempotent(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    service = DurableRequestService(database)
    created = create_request(service, "request-key-one")
    located = service.set_location(
        driver_session_id="driver-one",
        request_id=created["request_id"],
        expected_version=created["version"],
        idempotency_key="location-key-one",
        location_request={
            "latitude": 21.012,
            "longitude": 105.849,
            "connector_type": "CCS2",
            "required_energy_kwh": 11.2,
            "max_power_kw": 36,
            "energy_deadline_at": "2026-08-25T01:30:00+07:00",
            "candidate_limit": 10,
        },
    )

    triggered = service.trigger_reoptimization(
        reason="CHARGER_FAULT",
        trigger_event_id="runtime-fault-one",
        source="RUNTIME",
        request_id=created["request_id"],
        event_payload={"station_id": "vn-c-hno0024"},
    )
    repeated = service.trigger_reoptimization(
        reason="CHARGER_FAULT",
        trigger_event_id="runtime-fault-one",
        source="RUNTIME",
        request_id=created["request_id"],
        event_payload={"station_id": "vn-c-hno0024"},
    )

    assert triggered["queued_count"] == 1
    assert repeated["queued_count"] == 0
    persisted = service.get_request(created["request_id"])
    assert persisted is not None
    assert persisted["status"] == "REVALIDATING"
    assert persisted["version"] == located["version"] + 1
    assert persisted["projection"]["offers"] == []
    assert service.list_events(request_id=created["request_id"])[-1]["event_type"] == "CHARGER_FAULT"
    with database.transaction() as session:
        jobs = list(session.scalars(select(OptimizationJobRow).order_by(OptimizationJobRow.created_at)))
        assert [job.status for job in jobs] == ["SUPERSEDED", "SUPERSEDED", "QUEUED"]


def test_expired_offer_enqueues_revalidation_and_invalidates_selection_evidence(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    service = DurableRequestService(database)
    created = create_request(service, "request-key-one")
    service.set_location(
        driver_session_id="driver-one",
        request_id=created["request_id"],
        expected_version=created["version"],
        idempotency_key="location-key-one",
        location_request={
            "latitude": 21.012,
            "longitude": 105.849,
            "connector_type": "CCS2",
            "required_energy_kwh": 11.2,
            "max_power_kw": 36,
            "energy_deadline_at": "2026-08-25T01:30:00+07:00",
            "candidate_limit": 10,
        },
    )

    def execute(snapshot: dict, request_id: str) -> OptimizationOutcome:
        del snapshot
        return OptimizationOutcome(
            offers=({"offer_id": "expiring-offer", "station_id": "vn-c-hno0024", "status": "VERIFIED_FEASIBLE"},),
            request_status="OPTIONS_AVAILABLE",
        )

    OptimizationWorker(database, execute, worker_id="worker-one").run_once()
    with database.transaction() as session:
        offer = session.get(RecommendationOfferRow, "expiring-offer")
        assert offer is not None
        offer.expires_at = datetime(2026, 8, 23, tzinfo=UTC)

    triggered = service.trigger_expired_offers(trigger_event_id="expiry-pass-one")
    assert triggered["queued_count"] == 1
    persisted = service.get_request(created["request_id"])
    assert persisted is not None
    assert persisted["status"] == "REVALIDATING"
    assert persisted["projection"]["offers"] == []
    with database.transaction() as session:
        offer = session.get(RecommendationOfferRow, "expiring-offer")
        assert offer is not None
        assert offer.invalidated_at is not None
        assert offer.invalidation_reason == "OFFER_EXPIRED"

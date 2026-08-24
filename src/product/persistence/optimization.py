from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.product.persistence.database import Database
from src.product.persistence.models import (
    OptimizationJobRow,
    OptimizationRunRow,
    PolicyRunResultRow,
    ProductEventRow,
    ProductRequestRow,
    RecommendationOfferRow,
    StationCatalogSnapshotRow,
    utc_now,
)


@dataclass(frozen=True)
class OptimizationJob:
    job_id: str
    request_id: str
    trigger_event_id: str
    reason: str
    deduplication_key: str
    status: str
    attempt_count: int


@dataclass(frozen=True)
class OptimizationOutcome:
    offers: tuple[dict[str, Any], ...] = ()
    policy_results: tuple[dict[str, Any], ...] = ()
    solver_metadata: dict[str, Any] | None = None
    request_status: str | None = None
    artifacts: dict[str, Any] | None = None


class OptimizationExecutor(Protocol):
    def __call__(self, snapshot: dict[str, Any], request_id: str) -> OptimizationOutcome: ...


class OptimizationRepository:
    """Transactional persistence for durable optimization work."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def enqueue(
        self,
        *,
        request_id: str,
        trigger_event_id: str,
        reason: str,
        deduplication_key: str,
        available_at: datetime | None = None,
    ) -> OptimizationJob:
        existing = self.session.scalar(
            select(OptimizationJobRow).where(
                OptimizationJobRow.deduplication_key == deduplication_key
            )
        )
        if existing is not None:
            return self._job(existing)
        row = OptimizationJobRow(
            job_id=str(uuid4()),
            request_id=request_id,
            trigger_event_id=trigger_event_id,
            reason=reason,
            deduplication_key=deduplication_key,
            status="QUEUED",
            attempt_count=0,
            available_at=available_at or utc_now(),
        )
        try:
            with self.session.begin_nested():
                self.session.add(row)
                self.session.flush()
        except IntegrityError:
            concurrent = self.session.scalar(
                select(OptimizationJobRow).where(
                    OptimizationJobRow.deduplication_key == deduplication_key
                )
            )
            if concurrent is None:
                raise
            row = concurrent
        return self._job(row)

    def get_job(self, job_id: str) -> OptimizationJob | None:
        row = self.session.get(OptimizationJobRow, job_id)
        return None if row is None else self._job(row)

    def get_job_by_deduplication_key(self, deduplication_key: str) -> OptimizationJob | None:
        row = self.session.scalar(
            select(OptimizationJobRow).where(
                OptimizationJobRow.deduplication_key == deduplication_key
            )
        )
        return None if row is None else self._job(row)

    def claim_next(
        self,
        *,
        worker_id: str,
        now: datetime | None = None,
        claim_lease: timedelta = timedelta(minutes=2),
    ) -> OptimizationJob | None:
        claim_time = now or utc_now()
        stale_before = claim_time - claim_lease
        stale_rows = list(
            self.session.scalars(
                select(OptimizationJobRow).where(
                    OptimizationJobRow.status == "CLAIMED",
                    OptimizationJobRow.claimed_at <= stale_before,
                )
            )
        )
        for stale in stale_rows:
            stale.status = "RETRY"
            stale.worker_id = None
            stale.available_at = claim_time
            stale.last_error_code = "WORKER_LEASE_EXPIRED"
            stale.updated_at = claim_time
            for run in self.session.scalars(
                select(OptimizationRunRow).where(
                    OptimizationRunRow.job_id == stale.job_id,
                    OptimizationRunRow.status == "RUNNING",
                )
            ):
                run.status = "FAILED"
                run.completed_at = claim_time
                run.duration_ms = max(
                    0, int((claim_time - self._utc(run.started_at)).total_seconds() * 1000)
                )
                run.solver_metadata = {"error_code": "WORKER_LEASE_EXPIRED"}
        if stale_rows:
            self.session.flush()
        statement = (
            select(OptimizationJobRow)
            .where(
                OptimizationJobRow.status.in_(("QUEUED", "RETRY")),
                OptimizationJobRow.available_at <= claim_time,
            )
            .order_by(OptimizationJobRow.available_at, OptimizationJobRow.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        row = self.session.scalar(statement)
        if row is None:
            return None
        row.status = "CLAIMED"
        row.worker_id = worker_id
        row.claimed_at = claim_time
        row.updated_at = claim_time
        row.attempt_count += 1
        self.session.flush()
        return self._job(row)

    def fail_job(
        self,
        job_id: str,
        *,
        run_id: str,
        error_code: str,
        max_attempts: int,
        retry_delay: timedelta = timedelta(seconds=1),
    ) -> None:
        row = self.session.get(OptimizationJobRow, job_id)
        if row is None:
            raise LookupError(job_id)
        now = utc_now()
        run = self.session.get(OptimizationRunRow, run_id)
        if run is not None:
            run.status = "SUPERSEDED" if row.status == "SUPERSEDED" else "FAILED"
            run.completed_at = now
            run.duration_ms = max(0, int((now - self._utc(run.started_at)).total_seconds() * 1000))
            run.solver_metadata = {"error_code": error_code[:80]}
        if row.status == "SUPERSEDED":
            return
        row.last_error_code = error_code[:80]
        row.worker_id = None
        row.updated_at = now
        if row.attempt_count >= max_attempts:
            row.status = "FAILED"
            row.completed_at = now
            request = self.session.get(ProductRequestRow, row.request_id)
            if request is not None:
                projection = dict(request.projection)
                projection["optimization"] = {
                    "job_id": row.job_id,
                    "status": "FAILED",
                    "error_code": row.last_error_code,
                }
                request.projection = projection
                request.status = "OPTIMIZATION_FAILED"
                request.version += 1
                request.updated_at = now
                self.session.add(
                    ProductEventRow(
                        event_id=str(uuid4()),
                        request_id=request.request_id,
                        event_type="OPTIMIZATION_FAILED",
                        source="PRODUCT",
                        payload={
                            "job_id": row.job_id,
                            "error_code": row.last_error_code,
                            "attempt_count": row.attempt_count,
                            "request_version": request.version,
                        },
                    )
                )
        else:
            row.status = "RETRY"
            row.available_at = now + retry_delay

    def build_network_snapshot(self) -> tuple[str, dict[str, Any]]:
        request_rows = list(
            self.session.scalars(
                select(ProductRequestRow)
                .where(ProductRequestRow.status.notin_(("COMPLETED", "DEPARTED", "CANCELLED")))
                .order_by(ProductRequestRow.request_id)
            )
        )
        station_version = self.session.scalar(
            select(StationCatalogSnapshotRow.snapshot_version)
            .order_by(StationCatalogSnapshotRow.imported_at.desc())
            .limit(1)
        )
        snapshot = {
            "schema_version": "p036-network-snapshot-v1",
            "station_catalog_version": station_version,
            "requests": [
                {
                    "request_id": row.request_id,
                    "version": row.version,
                    "status": row.status,
                    "constraints": dict(row.projection).get("canonical_request"),
                    "selection_intent": dict(row.projection).get("selection_intent"),
                }
                for row in request_rows
            ],
            "runtime": {"source": "UNAVAILABLE", "observations": []},
        }
        canonical = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest(), snapshot

    def invalidate_current_offers(self, *, request_id: str, reason: str) -> int:
        result = self.session.execute(
            update(RecommendationOfferRow)
            .where(
                RecommendationOfferRow.request_id == request_id,
                RecommendationOfferRow.invalidated_at.is_(None),
            )
            .values(invalidated_at=utc_now(), invalidation_reason=reason[:120])
        )
        return result.rowcount or 0

    def supersede_pending_jobs(
        self,
        *,
        request_id: str,
        reason: str,
        exclude_job_id: str | None = None,
    ) -> int:
        now = utc_now()
        statement = update(OptimizationJobRow).where(
                OptimizationJobRow.request_id == request_id,
                OptimizationJobRow.status.in_(("QUEUED", "RETRY", "CLAIMED")),
            )
        if exclude_job_id is not None:
            statement = statement.where(OptimizationJobRow.job_id != exclude_job_id)
        result = self.session.execute(
            statement.values(
                status="SUPERSEDED",
                completed_at=now,
                updated_at=now,
                last_error_code=reason[:80],
            )
        )
        return result.rowcount or 0

    def expired_request_ids(self, *, now: datetime | None = None) -> tuple[str, ...]:
        expiry_time = now or utc_now()
        return tuple(
            self.session.scalars(
                select(RecommendationOfferRow.request_id)
                .where(
                    RecommendationOfferRow.invalidated_at.is_(None),
                    RecommendationOfferRow.expires_at.is_not(None),
                    RecommendationOfferRow.expires_at <= expiry_time,
                )
                .distinct()
                .order_by(RecommendationOfferRow.request_id)
            )
        )

    def start_run(
        self,
        job: OptimizationJob,
        *,
        network_snapshot_version: str,
        input_snapshot: dict[str, Any],
        objective_version: str,
    ) -> str:
        now = utc_now()
        run_id = str(uuid4())
        self.session.add(
            OptimizationRunRow(
                run_id=run_id,
                job_id=job.job_id,
                request_id=job.request_id,
                trigger_reason=job.reason,
                network_snapshot_version=network_snapshot_version,
                input_snapshot=input_snapshot,
                status="RUNNING",
                objective_version=objective_version,
                solver_metadata={},
                started_at=now,
            )
        )
        job_row = self.session.get(OptimizationJobRow, job.job_id)
        assert job_row is not None
        job_row.input_snapshot_hash = network_snapshot_version
        self.session.flush()
        return run_id

    def publish_result(self, *, run_id: str, outcome: OptimizationOutcome) -> None:
        run = self.session.get(OptimizationRunRow, run_id)
        if run is None:
            raise LookupError(run_id)
        now = utc_now()
        job = self.session.get(OptimizationJobRow, run.job_id)
        assert job is not None
        if job.status != "CLAIMED":
            run.status = "SUPERSEDED"
            run.completed_at = now
            run.duration_ms = max(0, int((now - self._utc(run.started_at)).total_seconds() * 1000))
            run.solver_metadata = {"publish_status": "STALE_JOB_SUPERSEDED"}
            return
        offer_ttl = max(30.0, float(os.getenv("P036_OFFER_TTL_SECONDS", "300")))
        expires_at = now + timedelta(seconds=offer_ttl)
        normalized_offers: list[dict[str, Any]] = []
        for index, source_payload in enumerate(outcome.offers, start=1):
            payload = dict(source_payload)
            payload["valid_until"] = expires_at.isoformat()
            normalized_offers.append(payload)
            station_id = str(payload["station_id"])
            source_version = str(payload.get("source_version") or run.network_snapshot_version)
            offer_id = str(payload.get("offer_id") or f"{run_id}:{station_id}")
            payload["offer_id"] = offer_id
            normalized_offers[-1] = payload
            self.session.add(
                RecommendationOfferRow(
                    offer_id=offer_id,
                    optimization_run_id=run_id,
                    request_id=run.request_id,
                    station_id=station_id,
                    charger_id=payload.get("charger_id"),
                    rank=int(payload.get("rank") or index),
                    status=str(payload.get("status") or "UNRESOLVED"),
                    source_version=source_version,
                    payload=payload,
                    expires_at=expires_at,
                )
            )
        for policy in outcome.policy_results:
            self.session.add(
                PolicyRunResultRow(
                    result_id=str(uuid4()),
                    optimization_run_id=run_id,
                    network_snapshot_version=run.network_snapshot_version,
                    policy_id=str(policy["policy_id"]),
                    policy_version=str(policy.get("policy_version") or "v1"),
                    request_denominator=int(policy["request_denominator"]),
                    metrics=dict(policy.get("metrics") or {}),
                )
            )
        run.status = "COMPLETED"
        run.completed_at = now
        run.duration_ms = max(0, int((now - self._utc(run.started_at)).total_seconds() * 1000))
        run.solver_metadata = dict(outcome.solver_metadata or {})
        job.status = "COMPLETED"
        job.completed_at = now
        job.updated_at = now
        request = self.session.get(ProductRequestRow, run.request_id)
        assert request is not None
        projection = dict(request.projection)
        offers = normalized_offers
        projection["optimization"] = {
            "run_id": run.run_id,
            "status": run.status,
            "network_snapshot_version": run.network_snapshot_version,
            "duration_ms": run.duration_ms,
        }
        projection["offers"] = offers
        if outcome.artifacts:
            projection.update(dict(outcome.artifacts))
        request.projection = projection
        request.status = outcome.request_status or ("OPTIONS_AVAILABLE" if offers else "NO_FEASIBLE_OPTION")
        request.version += 1
        request.updated_at = now
        self.session.add(
            ProductEventRow(
                event_id=str(uuid4()),
                request_id=request.request_id,
                event_type="OPTIMIZATION_COMPLETED",
                source="OPTIMIZER",
                payload={
                    "run_id": run.run_id,
                    "network_snapshot_version": run.network_snapshot_version,
                    "offer_count": len(offers),
                    "request_version": request.version,
                },
            )
        )

    @staticmethod
    def _job(row: OptimizationJobRow) -> OptimizationJob:
        return OptimizationJob(
            job_id=row.job_id,
            request_id=row.request_id,
            trigger_event_id=row.trigger_event_id,
            reason=row.reason,
            deduplication_key=row.deduplication_key,
            status=row.status,
            attempt_count=row.attempt_count,
        )

    @staticmethod
    def _utc(value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class OptimizationWorker:
    def __init__(
        self,
        database: Database,
        executor: OptimizationExecutor,
        *,
        worker_id: str,
        objective_version: str = "p036-objective-v1",
        max_attempts: int = 3,
        claim_lease: timedelta = timedelta(minutes=2),
    ) -> None:
        self.database = database
        self.executor = executor
        self.worker_id = worker_id
        self.objective_version = objective_version
        self.max_attempts = max_attempts
        self.claim_lease = claim_lease

    def run_once(self) -> str | None:
        with self.database.transaction() as session:
            repository = OptimizationRepository(session)
            job = repository.claim_next(worker_id=self.worker_id, claim_lease=self.claim_lease)
            if job is None:
                return None
            snapshot_version, snapshot = repository.build_network_snapshot()
            run_id = repository.start_run(
                job,
                network_snapshot_version=snapshot_version,
                input_snapshot=snapshot,
                objective_version=self.objective_version,
            )
        try:
            outcome = self.executor(snapshot, job.request_id)
        except Exception as error:
            with self.database.transaction() as session:
                OptimizationRepository(session).fail_job(
                    job.job_id,
                    run_id=run_id,
                    error_code=type(error).__name__,
                    max_attempts=self.max_attempts,
                )
            return job.job_id
        with self.database.transaction() as session:
            OptimizationRepository(session).publish_result(run_id=run_id, outcome=outcome)
        return job.job_id

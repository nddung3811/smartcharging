from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from src.product.persistence.database import Database
from src.product.persistence.optimization import OptimizationRepository
from src.product.persistence.repositories import ProductRepository, RequestRecord


class RequestAccessError(LookupError):
    pass


def _iso_utc(value: datetime) -> str:
    """Serialize DB datetimes as unambiguous UTC, including SQLite's naive values."""

    normalized = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return normalized.isoformat().replace("+00:00", "Z")


class DurableRequestService:
    """Transaction boundary for durable request/session state.

    Instances contain configuration only. All business state is read from and written
    to the injected database, so multiple API processes share one projection.
    """

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_request(
        self,
        *,
        driver_session_id: str,
        utterance: str,
        idempotency_key: str,
        defer_optimization: bool = False,
    ) -> dict[str, Any]:
        normalized_utterance = utterance.strip()
        fingerprint = self._fingerprint(
            {
                "driver_session_id": driver_session_id,
                "utterance": normalized_utterance,
                "defer_optimization": defer_optimization,
            }
        )
        scope = f"create-request:{driver_session_id}"
        with self.database.transaction() as session:
            repository = ProductRepository(session)
            repeated = repository.get_idempotent_response(
                scope=scope,
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
            )
            if repeated is not None:
                return repeated
            request_id = str(uuid4())
            record = repository.create_request(
                request_id=request_id,
                driver_session_id=driver_session_id,
                utterance=normalized_utterance,
                status="SUBMITTED",
                projection={"conversation": [{"role": "driver", "content": normalized_utterance}]},
            )
            repository.append_turn(request_id, role="driver", content=normalized_utterance)
            event_id = str(uuid4())
            repository.append_event(
                event_id=event_id,
                request_id=request_id,
                event_type="REQUEST_SUBMITTED",
                source="DRIVER",
                payload={"version": record.version, "status": record.status},
            )
            if defer_optimization:
                projection = dict(record.projection)
                projection["conversation_context"] = {
                    "facts": {},
                    "missing_fields": ["vehicle_or_energy", "deadline", "location"],
                    "mode": "DETERMINISTIC_CONTEXT",
                }
                record = repository.update_request(
                    request_id,
                    expected_version=record.version,
                    status="CLARIFICATION_REQUIRED",
                    projection=projection,
                )
                response = self._payload(record)
                repository.remember_idempotent_response(
                    scope=scope,
                    idempotency_key=idempotency_key,
                    request_fingerprint=fingerprint,
                    response_payload=response,
                )
                return response
            job = OptimizationRepository(session).enqueue(
                request_id=request_id,
                trigger_event_id=event_id,
                reason="REQUEST_SUBMITTED",
                deduplication_key=f"request:{request_id}:version:{record.version}",
            )
            projection = dict(record.projection)
            projection["optimization"] = {"job_id": job.job_id, "status": job.status}
            record = repository.update_request(
                request_id,
                expected_version=record.version,
                status="OPTIMIZING",
                projection=projection,
            )
            repository.append_event(
                event_id=str(uuid4()),
                request_id=request_id,
                event_type="OPTIMIZATION_QUEUED",
                source="PRODUCT",
                payload={"job_id": job.job_id, "reason": job.reason, "version": record.version},
            )
            response = self._payload(record)
            response["optimization"] = {"job_id": job.job_id, "status": job.status}
            repository.remember_idempotent_response(
                scope=scope,
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
                response_payload=response,
            )
            return response

    def create_driver_session(self) -> str:
        session_id = str(uuid4())
        with self.database.transaction() as session:
            ProductRepository(session).touch_driver_session(session_id)
        return session_id

    def list_requests(self, *, driver_session_id: str | None = None) -> list[dict[str, Any]]:
        with self.database.transaction() as session:
            return [
                self._payload(record)
                for record in ProductRepository(session).list_requests(driver_session_id=driver_session_id)
            ]

    def get_request(self, request_id: str) -> dict[str, Any] | None:
        with self.database.transaction() as session:
            record = ProductRepository(session).get_request(request_id)
            return None if record is None else self._payload(record)

    def get_driver_request(self, *, driver_session_id: str, request_id: str) -> dict[str, Any] | None:
        record = self.get_request(request_id)
        if record is None or record["driver_session_id"] != driver_session_id:
            return None
        return record

    def record_conversation_exchange(
        self,
        *,
        driver_session_id: str,
        request_id: str,
        driver_content: str,
        assistant_content: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        with self.database.transaction() as session:
            repository = ProductRepository(session)
            current = repository.get_request(request_id)
            if current is None or current.driver_session_id != driver_session_id:
                raise RequestAccessError("request not found")
            turns = repository.list_turns(request_id)
            if not turns or turns[-1].role != "driver" or turns[-1].content != driver_content:
                repository.append_turn(request_id, role="driver", content=driver_content)
            repository.append_turn(request_id, role="assistant", content=assistant_content)
            turns = repository.list_turns(request_id)
            projection = dict(current.projection)
            projection["conversation"] = [
                {"role": turn.role, "content": turn.content} for turn in turns[-20:]
            ]
            projection["conversation_context"] = dict(context)
            updated = repository.update_request(
                request_id,
                expected_version=current.version,
                status=current.status,
                projection=projection,
            )
            repository.append_event(
                event_id=str(uuid4()),
                request_id=request_id,
                event_type="CONVERSATION_TURN_RECORDED",
                source="AGENT",
                payload={
                    "request_version": updated.version,
                    "missing_fields": list(context.get("missing_fields") or []),
                    "mode": context.get("mode"),
                },
            )
            return self._payload(updated)

    def list_conversation_turns(
        self,
        *,
        driver_session_id: str,
        request_id: str,
    ) -> list[dict[str, Any]]:
        with self.database.transaction() as session:
            repository = ProductRepository(session)
            current = repository.get_request(request_id)
            if current is None or current.driver_session_id != driver_session_id:
                raise RequestAccessError("request not found")
            return [
                {
                    "role": turn.role,
                    "content": turn.content,
                    "ordinal": turn.ordinal,
                    "created_at": _iso_utc(turn.created_at),
                }
                for turn in repository.list_turns(request_id)
            ]

    def record_operator_exchange(
        self,
        *,
        request_id: str,
        operator_content: str,
        assistant_content: str,
        evidence_refs: list[str],
    ) -> dict[str, Any]:
        with self.database.transaction() as session:
            repository = ProductRepository(session)
            current = repository.get_request(request_id)
            if current is None:
                raise RequestAccessError("request not found")
            projection = dict(current.projection)
            history = list(projection.get("operator_conversation") or [])
            history.extend(
                [
                    {"role": "operator", "content": operator_content},
                    {"role": "assistant", "content": assistant_content, "evidence_refs": evidence_refs},
                ]
            )
            projection["operator_conversation"] = history[-20:]
            updated = repository.update_request(
                request_id,
                expected_version=current.version,
                status=current.status,
                projection=projection,
            )
            repository.append_event(
                event_id=str(uuid4()),
                request_id=request_id,
                event_type="OPERATOR_ASSISTANT_TURN_RECORDED",
                source="AGENT",
                payload={"request_version": updated.version, "evidence_refs": evidence_refs},
            )
            return self._payload(updated)

    def submit_selection(
        self,
        *,
        driver_session_id: str,
        request_id: str,
        station_id: str,
        expected_version: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        fingerprint = self._fingerprint(
            {
                "driver_session_id": driver_session_id,
                "request_id": request_id,
                "station_id": station_id,
                "expected_version": expected_version,
            }
        )
        scope = f"select-station:{request_id}"
        with self.database.transaction() as session:
            repository = ProductRepository(session)
            repeated = repository.get_idempotent_response(
                scope=scope,
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
            )
            if repeated is not None:
                return repeated
            current = repository.get_request(request_id)
            if current is None or current.driver_session_id != driver_session_id:
                raise RequestAccessError("request not found")
            projection = dict(current.projection)
            projection["selection_intent"] = {"station_id": station_id}
            updated = repository.update_request(
                request_id,
                expected_version=expected_version,
                status="SELECTION_SUBMITTED",
                projection=projection,
            )
            selection_event_id = str(uuid4())
            repository.append_event(
                event_id=selection_event_id,
                request_id=request_id,
                event_type="DRIVER_SELECTION_SUBMITTED",
                source="DRIVER",
                payload={"station_id": station_id, "version": updated.version},
            )
            job = OptimizationRepository(session).enqueue(
                request_id=request_id,
                trigger_event_id=selection_event_id,
                reason="DRIVER_SELECTION_SUBMITTED",
                deduplication_key=f"selection:{request_id}:version:{updated.version}:{station_id}",
            )
            projection = dict(updated.projection)
            projection["optimization"] = {"job_id": job.job_id, "status": job.status}
            updated = repository.update_request(
                request_id,
                expected_version=updated.version,
                status="REVALIDATING",
                projection=projection,
            )
            response = self._payload(updated)
            response["optimization"] = {"job_id": job.job_id, "status": job.status}
            repository.remember_idempotent_response(
                scope=scope,
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
                response_payload=response,
            )
            return response

    def set_location(
        self,
        *,
        driver_session_id: str,
        request_id: str,
        expected_version: int,
        location_request: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        fingerprint = self._fingerprint(
            {
                "driver_session_id": driver_session_id,
                "request_id": request_id,
                "expected_version": expected_version,
                "location_request": location_request,
            }
        )
        scope = f"set-location:{request_id}"
        with self.database.transaction() as session:
            repository = ProductRepository(session)
            repeated = repository.get_idempotent_response(
                scope=scope,
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
            )
            if repeated is not None:
                return repeated
            current = repository.get_request(request_id)
            if current is None or current.driver_session_id != driver_session_id:
                raise RequestAccessError("request not found")
            event_id = str(uuid4())
            optimization = OptimizationRepository(session)
            optimization.supersede_pending_jobs(request_id=request_id, reason="LOCATION_UPDATED")
            job = optimization.enqueue(
                request_id=request_id,
                trigger_event_id=event_id,
                reason="LOCATION_UPDATED",
                deduplication_key=f"location:{request_id}:version:{expected_version + 1}",
            )
            projection = dict(current.projection)
            projection["canonical_request"] = dict(location_request)
            projection["offers"] = []
            projection["optimization"] = {"job_id": job.job_id, "status": job.status}
            updated = repository.update_request(
                request_id,
                expected_version=expected_version,
                status="OPTIMIZING",
                projection=projection,
            )
            optimization.invalidate_current_offers(
                request_id=request_id,
                reason="LOCATION_UPDATED",
            )
            repository.append_event(
                event_id=event_id,
                request_id=request_id,
                event_type="LOCATION_UPDATED",
                source="DRIVER",
                payload={"job_id": job.job_id, "version": updated.version},
            )
            response = self._payload(updated)
            response["optimization"] = {"job_id": job.job_id, "status": job.status}
            repository.remember_idempotent_response(
                scope=scope,
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
                response_payload=response,
            )
            return response

    def list_events(self, *, after_sequence: int = 0, request_id: str | None = None) -> list[dict[str, Any]]:
        with self.database.transaction() as session:
            rows = ProductRepository(session).list_events(after_sequence=after_sequence)
            return [
                {
                    "sequence": row.sequence,
                    "event_id": row.event_id,
                    "request_id": row.request_id,
                    "event_type": row.event_type,
                    "source": row.source,
                    "payload": dict(row.payload),
                    "occurred_at": _iso_utc(row.occurred_at),
                }
                for row in rows
                if request_id is None or row.request_id == request_id
            ]

    def trigger_reoptimization(
        self,
        *,
        reason: str,
        trigger_event_id: str,
        source: str,
        request_id: str | None = None,
        event_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        allowed_reasons = {"OFFER_EXPIRED", "CHARGER_FAULT", "RUNTIME_STATE_CHANGED", "ROLLING_TICK"}
        if reason not in allowed_reasons:
            raise ValueError(f"unsupported reoptimization reason: {reason}")
        with self.database.transaction() as session:
            repository = ProductRepository(session)
            optimization = OptimizationRepository(session)
            records = repository.list_requests()
            if request_id is not None:
                records = [record for record in records if record.request_id == request_id]
                if not records:
                    raise RequestAccessError("request not found")
            queued: list[dict[str, Any]] = []
            for current in records:
                if current.status in {"COMPLETED", "DEPARTED", "CANCELLED"}:
                    continue
                if not dict(current.projection).get("canonical_request"):
                    continue
                deduplication_key = (
                    f"trigger:{reason}:{trigger_event_id}:{current.request_id}"
                )
                if optimization.get_job_by_deduplication_key(deduplication_key) is not None:
                    continue
                durable_event_id = str(
                    uuid5(NAMESPACE_URL, f"p036:{reason}:{trigger_event_id}:{current.request_id}")
                )
                job = optimization.enqueue(
                    request_id=current.request_id,
                    trigger_event_id=durable_event_id,
                    reason=reason,
                    deduplication_key=deduplication_key,
                )
                optimization.supersede_pending_jobs(
                    request_id=current.request_id,
                    reason=reason,
                    exclude_job_id=job.job_id,
                )
                optimization.invalidate_current_offers(request_id=current.request_id, reason=reason)
                projection = dict(current.projection)
                projection["offers"] = []
                projection["optimization"] = {"job_id": job.job_id, "status": job.status, "reason": reason}
                updated = repository.update_request(
                    current.request_id,
                    expected_version=current.version,
                    status="REVALIDATING",
                    projection=projection,
                )
                repository.append_event(
                    event_id=durable_event_id,
                    request_id=current.request_id,
                    event_type=reason,
                    source=source,
                    payload={
                        **dict(event_payload or {}),
                        "external_event_id": trigger_event_id,
                        "job_id": job.job_id,
                        "version": updated.version,
                    },
                )
                queued.append({"request_id": current.request_id, "job_id": job.job_id})
            return {"reason": reason, "queued_count": len(queued), "jobs": queued}

    def trigger_expired_offers(self, *, trigger_event_id: str) -> dict[str, Any]:
        with self.database.transaction() as session:
            request_ids = OptimizationRepository(session).expired_request_ids()
        jobs: list[dict[str, Any]] = []
        for expired_request_id in request_ids:
            result = self.trigger_reoptimization(
                reason="OFFER_EXPIRED",
                trigger_event_id=f"{trigger_event_id}:{expired_request_id}",
                source="SCHEDULER",
                request_id=expired_request_id,
            )
            jobs.extend(result["jobs"])
        return {"reason": "OFFER_EXPIRED", "queued_count": len(jobs), "jobs": jobs}

    def reset_driver_demo(self, driver_session_id: str) -> int:
        with self.database.transaction() as session:
            return ProductRepository(session).reset_demo_scope(driver_session_id)

    @staticmethod
    def _fingerprint(payload: dict[str, Any]) -> str:
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _payload(record: RequestRecord) -> dict[str, Any]:
        payload = asdict(record)
        payload["created_at"] = _iso_utc(record.created_at)
        payload["updated_at"] = _iso_utc(record.updated_at)
        return payload

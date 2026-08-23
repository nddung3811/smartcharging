from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from typing import Any
from uuid import uuid4

from src.product.persistence.database import Database
from src.product.persistence.repositories import ProductRepository, RequestRecord


class RequestAccessError(LookupError):
    pass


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
    ) -> dict[str, Any]:
        normalized_utterance = utterance.strip()
        fingerprint = self._fingerprint(
            {"driver_session_id": driver_session_id, "utterance": normalized_utterance}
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
                projection={"conversation": [{"role": "driver", "content": normalized_utterance}]},
            )
            repository.append_turn(request_id, role="driver", content=normalized_utterance)
            repository.append_event(
                event_id=str(uuid4()),
                request_id=request_id,
                event_type="REQUEST_SUBMITTED",
                source="DRIVER",
                payload={"version": record.version, "status": record.status},
            )
            response = self._payload(record)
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
            repository.append_event(
                event_id=str(uuid4()),
                request_id=request_id,
                event_type="DRIVER_SELECTION_SUBMITTED",
                source="DRIVER",
                payload={"station_id": station_id, "version": updated.version},
            )
            response = self._payload(updated)
            repository.remember_idempotent_response(
                scope=scope,
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
                response_payload=response,
            )
            return response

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
        payload["created_at"] = record.created_at.isoformat()
        payload["updated_at"] = record.updated_at.isoformat()
        return payload

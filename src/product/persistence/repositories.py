from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.product.persistence.models import (
    ConversationTurnRow,
    DriverSessionRow,
    IdempotencyRow,
    ProductEventRow,
    ProductRequestRow,
    utc_now,
)


class ConcurrentWriteError(RuntimeError):
    pass


class IdempotencyConflictError(RuntimeError):
    pass


@dataclass(frozen=True)
class RequestRecord:
    request_id: str
    driver_session_id: str
    status: str
    utterance: str
    projection: dict[str, Any]
    version: int
    created_at: datetime
    updated_at: datetime


class ProductRepository:
    """SQL repository. The caller owns the surrounding transaction."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def touch_driver_session(self, session_id: str) -> DriverSessionRow:
        row = self.session.get(DriverSessionRow, session_id)
        if row is None:
            row = DriverSessionRow(session_id=session_id)
            self.session.add(row)
            self.session.flush()
        else:
            row.last_seen_at = utc_now()
        return row

    def create_request(
        self,
        *,
        request_id: str,
        driver_session_id: str,
        utterance: str,
        status: str = "REQUESTED",
        projection: dict[str, Any] | None = None,
    ) -> RequestRecord:
        self.touch_driver_session(driver_session_id)
        row = ProductRequestRow(
            request_id=request_id,
            driver_session_id=driver_session_id,
            utterance=utterance,
            status=status,
            projection=projection or {},
        )
        self.session.add(row)
        self.session.flush()
        return self._record(row)

    def get_request(self, request_id: str) -> RequestRecord | None:
        row = self.session.get(ProductRequestRow, request_id)
        return None if row is None else self._record(row)

    def list_requests(self, *, driver_session_id: str | None = None) -> list[RequestRecord]:
        statement = select(ProductRequestRow)
        if driver_session_id is not None:
            statement = statement.where(ProductRequestRow.driver_session_id == driver_session_id)
        rows = self.session.scalars(statement.order_by(ProductRequestRow.created_at, ProductRequestRow.request_id))
        return [self._record(row) for row in rows]

    def update_request(
        self,
        request_id: str,
        *,
        expected_version: int,
        status: str,
        projection: dict[str, Any],
    ) -> RequestRecord:
        result = self.session.execute(
            update(ProductRequestRow)
            .where(
                ProductRequestRow.request_id == request_id,
                ProductRequestRow.version == expected_version,
            )
            .values(
                status=status,
                projection=projection,
                version=expected_version + 1,
                updated_at=utc_now(),
            )
        )
        if result.rowcount != 1:
            raise ConcurrentWriteError(f"stale request version: {request_id}:{expected_version}")
        self.session.flush()
        row = self.session.get(ProductRequestRow, request_id)
        assert row is not None
        return self._record(row)

    def append_turn(self, request_id: str, *, role: str, content: str) -> ConversationTurnRow:
        next_ordinal = self.session.scalar(
            select(ConversationTurnRow.ordinal)
            .where(ConversationTurnRow.request_id == request_id)
            .order_by(ConversationTurnRow.ordinal.desc())
            .limit(1)
        )
        row = ConversationTurnRow(
            request_id=request_id,
            ordinal=1 if next_ordinal is None else next_ordinal + 1,
            role=role,
            content=content,
        )
        self.session.add(row)
        self.session.flush()
        return row

    def list_turns(self, request_id: str, *, limit: int = 40) -> list[ConversationTurnRow]:
        rows = list(
            self.session.scalars(
                select(ConversationTurnRow)
                .where(ConversationTurnRow.request_id == request_id)
                .order_by(ConversationTurnRow.ordinal.desc())
                .limit(limit)
            )
        )
        return list(reversed(rows))

    def append_event(
        self,
        *,
        event_id: str,
        event_type: str,
        source: str,
        payload: dict[str, Any],
        request_id: str | None = None,
    ) -> ProductEventRow:
        row = ProductEventRow(
            event_id=event_id,
            request_id=request_id,
            event_type=event_type,
            source=source,
            payload=payload,
        )
        self.session.add(row)
        self.session.flush()
        return row

    def list_events(self, *, after_sequence: int = 0, limit: int = 200) -> list[ProductEventRow]:
        statement = (
            select(ProductEventRow)
            .where(ProductEventRow.sequence > after_sequence)
            .order_by(ProductEventRow.sequence)
            .limit(limit)
        )
        return list(self.session.scalars(statement))

    def remember_idempotent_response(
        self,
        *,
        scope: str,
        idempotency_key: str,
        request_fingerprint: str,
        response_payload: dict[str, Any],
    ) -> dict[str, Any]:
        existing = self.session.scalar(
            select(IdempotencyRow).where(
                IdempotencyRow.scope == scope,
                IdempotencyRow.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            if existing.request_fingerprint != request_fingerprint:
                raise IdempotencyConflictError("idempotency key reused with a different request")
            return dict(existing.response_payload)
        row = IdempotencyRow(
            scope=scope,
            idempotency_key=idempotency_key,
            request_fingerprint=request_fingerprint,
            response_payload=response_payload,
        )
        try:
            with self.session.begin_nested():
                self.session.add(row)
                self.session.flush()
        except IntegrityError:
            raise ConcurrentWriteError("concurrent idempotency claim") from None
        return dict(response_payload)

    def get_idempotent_response(
        self,
        *,
        scope: str,
        idempotency_key: str,
        request_fingerprint: str,
    ) -> dict[str, Any] | None:
        existing = self.session.scalar(
            select(IdempotencyRow).where(
                IdempotencyRow.scope == scope,
                IdempotencyRow.idempotency_key == idempotency_key,
            )
        )
        if existing is None:
            return None
        if existing.request_fingerprint != request_fingerprint:
            raise IdempotencyConflictError("idempotency key reused with a different request")
        return dict(existing.response_payload)

    def reset_demo_scope(self, driver_session_id: str) -> int:
        request_ids = select(ProductRequestRow.request_id).where(
            ProductRequestRow.driver_session_id == driver_session_id
        )
        self.session.execute(delete(ProductEventRow).where(ProductEventRow.request_id.in_(request_ids)))
        result = self.session.execute(
            delete(ProductRequestRow).where(ProductRequestRow.driver_session_id == driver_session_id)
        )
        return result.rowcount or 0

    @staticmethod
    def _record(row: ProductRequestRow) -> RequestRecord:
        return RequestRecord(
            request_id=row.request_id,
            driver_session_id=row.driver_session_id,
            status=row.status,
            utterance=row.utterance,
            projection=dict(row.projection),
            version=row.version,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

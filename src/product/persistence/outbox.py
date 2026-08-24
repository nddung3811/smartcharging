from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.product.persistence.models import OutboxEventRow, utc_now


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class OutboxService:
    """Transactional event hand-off with retry and abandoned-claim recovery."""

    def enqueue(
        self,
        session,
        *,
        event_type: str,
        aggregate_type: str,
        aggregate_id: str,
        payload: dict[str, Any],
        deduplication_key: str,
        available_at: datetime,
    ) -> None:
        row = OutboxEventRow(
            outbox_id=str(uuid4()),
            event_type=event_type,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            payload=payload,
            deduplication_key=deduplication_key,
            status="PENDING",
            available_at=_utc(available_at),
        )
        try:
            with session.begin_nested():
                session.add(row)
                session.flush()
        except IntegrityError:
            pass

    def dispatch_due(
        self,
        database,
        *,
        handler: Callable[[dict[str, Any]], None],
        now: datetime | None = None,
        batch_size: int = 50,
    ) -> dict[str, int]:
        current = _utc(now or utc_now())
        reclaimed_before = current - timedelta(minutes=5)
        claimed: list[dict[str, Any]] = []
        with database.transaction() as session:
            rows = list(
                session.scalars(
                    select(OutboxEventRow)
                    .where(
                        OutboxEventRow.available_at <= current,
                        (
                            (OutboxEventRow.status == "PENDING")
                            | (
                                (OutboxEventRow.status == "PROCESSING")
                                & (OutboxEventRow.claimed_at <= reclaimed_before)
                            )
                        ),
                    )
                    .order_by(OutboxEventRow.created_at)
                    .limit(batch_size)
                    .with_for_update(skip_locked=True)
                )
            )
            for row in rows:
                row.status = "PROCESSING"
                row.claimed_at = current
                row.attempt_count += 1
                row.updated_at = current
                claimed.append({"outbox_id": row.outbox_id, "event_type": row.event_type, **dict(row.payload)})

        completed = failed = 0
        for event in claimed:
            try:
                handler(event)
            except Exception as error:  # The outbox must retain provider failures for retry.
                failed += 1
                with database.transaction() as session:
                    row = session.get(OutboxEventRow, event["outbox_id"])
                    if row is not None:
                        row.status = "DEAD_LETTER" if row.attempt_count >= 8 else "PENDING"
                        row.available_at = current + timedelta(seconds=min(300, 2 ** row.attempt_count))
                        row.last_error_code = type(error).__name__[:120]
                        row.updated_at = current
                continue
            completed += 1
            with database.transaction() as session:
                row = session.get(OutboxEventRow, event["outbox_id"])
                if row is not None:
                    row.status = "COMPLETED"
                    row.completed_at = current
                    row.last_error_code = None
                    row.updated_at = current
        return {"claimed": len(claimed), "completed": completed, "failed": failed}

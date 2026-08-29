from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.db.models.optimization_run import OptimizationRun
from src.repositories.optimization_run import OptimizationRunRepository
from src.services.base import ResourceNotFoundError, utc_now

OBJECTIVE_VERSION = "verified_m3_canonical_v1"
logger = logging.getLogger(__name__)


def stable_input_hash(snapshot: dict[str, Any]) -> str:
    encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(encoded).hexdigest()


class OptimizationRunService:
    """Persist read-only audit evidence for verified recommendation executions."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.runs = OptimizationRunRepository(session)

    async def start(
        self,
        *,
        user_id: uuid.UUID,
        request_id: uuid.UUID,
        trigger_reason: str,
        input_snapshot: dict[str, Any],
    ) -> OptimizationRun:
        return await self.runs.create(
            {
                "user_id": user_id,
                "request_id": request_id,
                "trigger_reason": trigger_reason,
                "input_snapshot": input_snapshot,
                "input_hash": stable_input_hash(input_snapshot),
                "objective_version": OBJECTIVE_VERSION,
                "status": "running",
                "solver_metadata": {},
                "result_summary": {},
            }
        )

    @classmethod
    async def start_durable(
        cls,
        *,
        user_id: uuid.UUID,
        request_id: uuid.UUID,
        trigger_reason: str,
        input_snapshot: dict[str, Any],
    ) -> OptimizationRun:
        """Create audit evidence outside the caller's business transaction."""
        async with AsyncSessionLocal() as audit_session:
            run = await cls(audit_session).start(
                user_id=user_id,
                request_id=request_id,
                trigger_reason=trigger_reason,
                input_snapshot=input_snapshot,
            )
            await audit_session.commit()
            await audit_session.refresh(run)
            return run

    async def finish(
        self,
        run: OptimizationRun,
        *,
        status: str,
        duration_ms: int,
        network_snapshot_version: str | None = None,
        error_code: str | None = None,
        solver_metadata: dict[str, Any] | None = None,
        result_summary: dict[str, Any] | None = None,
        completed_at: datetime | None = None,
    ) -> OptimizationRun:
        return await self.runs.update(
            run,
            {
                "status": status,
                "duration_ms": duration_ms,
                "network_snapshot_version": network_snapshot_version,
                "error_code": error_code,
                "solver_metadata": solver_metadata or {},
                "result_summary": result_summary or {},
                "completed_at": completed_at or utc_now(),
            },
        )

    async def finish_in_transaction(self, run_id: uuid.UUID, **values: Any) -> OptimizationRun:
        """Finish success evidence in the same transaction as persisted offers."""
        run = await self.session.get(OptimizationRun, run_id)
        if run is None:
            raise ResourceNotFoundError("Optimization run not found")
        return await self.finish(run, **values)

    @classmethod
    async def finish_durable(cls, run_id: uuid.UUID, **values: Any) -> None:
        """Finish audit evidence without obscuring the domain result on audit failure."""
        try:
            async with AsyncSessionLocal() as audit_session:
                run = await audit_session.get(OptimizationRun, run_id)
                if run is None:
                    logger.warning("optimization audit run disappeared: %s", run_id)
                    return
                await cls(audit_session).finish(run, **values)
                await audit_session.commit()
        except Exception:
            logger.exception("unable to finish optimization audit run: %s", run_id)

    async def list_for_operator(
        self, *, request_id: uuid.UUID | None = None, status: str | None = None, limit: int = 50
    ) -> list[OptimizationRun]:
        return await self.runs.list_for_operator(request_id=request_id, status=status, limit=limit)

    async def get_for_operator(self, run_id: uuid.UUID) -> OptimizationRun:
        run = await self.runs.get_by_id(run_id)
        if run is None:
            raise ResourceNotFoundError("Optimization run not found")
        return run

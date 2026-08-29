import uuid

from fastapi import APIRouter, Query

from src.api.deps import DatabaseSession, OperatorUser
from src.schemas.optimization_run import OptimizationRunDetailResponse, OptimizationRunResponse
from src.services.optimization_run import OptimizationRunService

router = APIRouter(prefix="/optimization-runs", tags=["Optimization Runs"])


@router.get("", response_model=list[OptimizationRunResponse])
async def list_optimization_runs(
    db: DatabaseSession,
    operator: OperatorUser,
    request_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
) -> list[OptimizationRunResponse]:
    del operator
    rows = await OptimizationRunService(db).list_for_operator(
        request_id=request_id,
        status=status,
        limit=limit,
    )
    return [OptimizationRunResponse.model_validate(row) for row in rows]


@router.get("/{run_id}", response_model=OptimizationRunDetailResponse)
async def get_optimization_run(
    run_id: uuid.UUID,
    db: DatabaseSession,
    operator: OperatorUser,
) -> OptimizationRunDetailResponse:
    del operator
    return OptimizationRunDetailResponse.model_validate(
        await OptimizationRunService(db).get_for_operator(run_id)
    )

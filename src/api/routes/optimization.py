from fastapi import APIRouter

from src.api.deps import DatabaseSession, OperatorUser
from src.models.schemas.optimization import FleetOptimizationResponse
from src.services.fleet_optimization import FleetOptimizationService

router = APIRouter(prefix="/optimization", tags=["Fleet Optimization"])


@router.post("/run", response_model=FleetOptimizationResponse)
async def run_fleet_optimization(db: DatabaseSession, operator: OperatorUser):
    return await FleetOptimizationService(db).run(operator)

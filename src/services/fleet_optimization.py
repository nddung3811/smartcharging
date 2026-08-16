import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.user import User
from src.models.schemas.optimization import FleetOptimizationItem, FleetOptimizationResponse
from src.optimization.exceptions import OptimizationError
from src.repositories.charging_request import ChargingRequestRepository
from src.services.smart_charging import SmartChargingService


class FleetOptimizationService:
    """Rolling batch coordinator with one consistent, serialized allocation order.

    The optimizer remains replaceable by MILP/CP-SAT; this implementation provides
    deterministic deadline/priority scheduling and station/connector constraints now.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.requests = ChargingRequestRepository(session)

    async def run(self, actor: User) -> FleetOptimizationResponse:
        batch_id = uuid.uuid4()
        requests = await self.requests.list_schedulable()
        results: list[FleetOptimizationItem] = []
        for request in requests:
            try:
                async with self.session.begin_nested():
                    schedule = await SmartChargingService(self.session).optimize_request(
                        request.id,
                        actor,
                        idempotency_key=f"fleet-{batch_id}-{request.id}",
                    )
                results.append(
                    FleetOptimizationItem(
                        request_id=request.id, schedule_id=schedule.id, status="scheduled"
                    )
                )
            except OptimizationError as exc:
                await self.requests.update_status(request, ChargingRequestStatus.INFEASIBLE)
                results.append(
                    FleetOptimizationItem(
                        request_id=request.id, status="infeasible", message=str(exc)
                    )
                )
        return FleetOptimizationResponse(
            batch_id=batch_id,
            considered=len(requests),
            scheduled=sum(item.status == "scheduled" for item in results),
            infeasible=sum(item.status == "infeasible" for item in results),
            results=results,
        )

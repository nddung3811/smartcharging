from datetime import timedelta
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.vehicle import VehicleRepository
from src.schemas.charging_session import ChargingSessionResponse
from src.services.base import ResourceNotFoundError, utc_now
from src.services.billing import BillingService


@tool
async def get_active_charging_session(
    vehicle_id: UUID | None = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Xem phiên sạc đang hoạt động của user, có thể lọc theo xe.

    Args:
        vehicle_id: ID xe cần xem; bỏ trống để lấy mọi phiên đang hoạt động.
    """

    async def operation() -> dict[str, Any]:
        repository = ChargingSessionRepository(db)
        if vehicle_id is not None:
            session = await repository.get_active_by_vehicle(vehicle_id)
            sessions = [session] if session is not None else []
        else:
            sessions = await repository.list_active()

        owned = []
        for session in sessions:
            vehicle = await VehicleRepository(db).get_by_id_for_user(session.vehicle_id, user_id)
            if vehicle is None:
                continue
            energy_fee, idle_fee, total = BillingService.calculate(session, utc_now())
            item = ChargingSessionResponse.model_validate(session).model_dump(mode="json")
            item.update(
                estimated_current_total=str(total),
                energy_fee=str(energy_fee),
                idle_fee=str(idle_fee),
                license_plate=vehicle.license_plate,
                vehicle_model_name=vehicle.vehicle_model.display_name,
            )
            if (
                session.current_soc is not None
                and session.current_power_kw > 0
                and session.current_soc < session.target_soc
            ):
                remaining_grid_kwh = (
                    vehicle.battery_capacity_kwh
                    * (session.target_soc - session.current_soc)
                    / Decimal("100")
                    / vehicle.charging_efficiency
                )
                item["estimated_completion_at"] = (
                    utc_now() + timedelta(seconds=float(remaining_grid_kwh / session.current_power_kw * 3600))
                ).isoformat()
            owned.append(item)

        if vehicle_id is not None and not owned:
            raise ResourceNotFoundError("Active charging session not found")
        return success(owned)

    return await run_tool(operation)

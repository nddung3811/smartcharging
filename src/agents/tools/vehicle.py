import uuid
from typing import Annotated, Any

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.models.schemas.vehicle import VehicleResponse
from src.repositories.charging_request import ChargingRequestRepository
from src.services.vehicle import VehicleService


@tool
async def list_user_vehicles(
    active_only: bool = True,
    available_for_new_request: bool = False,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Lấy danh sách xe thuộc user hiện tại.

    Args:
        active_only: Chỉ trả về xe đang hoạt động; mặc định là true.
    """

    async def operation() -> dict[str, Any]:
        vehicles = await VehicleService(db).list_for_user(
            user_id, active_only=active_only
        )
        if available_for_new_request:
            occupied_vehicle_ids = (
                await ChargingRequestRepository(
                    db
                ).list_unavailable_vehicle_ids_for_new_request(user_id)
            )
            vehicles = [
                vehicle
                for vehicle in vehicles
                if vehicle.id not in occupied_vehicle_ids
            ]
        return success([VehicleResponse.model_validate(item) for item in vehicles])

    return await run_tool(operation)


@tool
async def get_vehicle(
    vehicle_id: uuid.UUID,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Lấy chi tiết một xe của user hiện tại theo vehicle_id.

    Args:
        vehicle_id: ID của xe cần xem.
    """

    async def operation() -> dict[str, Any]:
        vehicle = await VehicleService(db).get_for_user(vehicle_id, user_id)
        return success(VehicleResponse.model_validate(vehicle))

    return await run_tool(operation)

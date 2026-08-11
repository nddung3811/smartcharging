import uuid
from typing import Annotated, Any

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.models.schemas.charging_session import ChargingSessionResponse
from src.repositories.charging_session import ChargingSessionRepository
from src.services.base import ResourceNotFoundError
from src.services.charging_request import ChargingRequestService


@tool
async def get_active_charging_session(
    vehicle_id: uuid.UUID | None = None,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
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
        request_service = ChargingRequestService(db)
        for session in sessions:
            try:
                await request_service.get_for_user(session.request_id, user_id)
            except ResourceNotFoundError:
                continue
            owned.append(ChargingSessionResponse.model_validate(session))

        if vehicle_id is not None and not owned:
            raise ResourceNotFoundError("Active charging session not found")
        return success(owned)

    return await run_tool(operation)

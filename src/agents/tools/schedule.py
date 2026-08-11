import uuid
from typing import Annotated, Any

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.models.schemas.charging_schedule import ChargingScheduleResponse
from src.models.schemas.charging_session import ChargingSessionResponse
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.user import UserRepository
from src.services.base import ResourceNotFoundError
from src.services.charging_request import ChargingRequestService
from src.services.smart_charging import SmartChargingService


@tool
async def optimize_charging_request(
    charging_request_id: uuid.UUID,
    idempotency_key: str | None = None,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Gọi Smart Charging Service để tạo lịch tối ưu cho yêu cầu sạc.

    Args:
        charging_request_id: ID yêu cầu sạc cần tối ưu.
        idempotency_key: Khóa chống tạo trùng khi retry, nếu có.
    """

    async def operation() -> dict[str, Any]:
        current_user = await UserRepository(db).get_active_by_id(user_id)
        if current_user is None:
            raise ResourceNotFoundError("Active user not found")
        schedule = await SmartChargingService(db).optimize_request(
            charging_request_id,
            current_user,
            idempotency_key=idempotency_key,
        )
        payload = ChargingScheduleResponse.model_validate(schedule).model_dump(mode="json")
        active_session = await ChargingSessionRepository(db).get_active_by_schedule(
            schedule.id
        )
        payload["active_session"] = (
            ChargingSessionResponse.model_validate(active_session).model_dump(mode="json")
            if active_session is not None
            else None
        )
        return success(payload)

    return await run_tool(operation)


@tool
async def get_charging_schedule(
    charging_request_id: uuid.UUID | None = None,
    charging_schedule_id: uuid.UUID | None = None,
    include_history: bool = False,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Lấy lịch sạc hiện tại, lịch cụ thể hoặc lịch mới nhất của một yêu cầu.

    Args:
        charging_request_id: ID yêu cầu để lấy lịch mới nhất; bỏ trống để lấy
            lịch hiện tại mới nhất thuộc user.
        charging_schedule_id: ID lịch cụ thể. Ưu tiên trường này nếu có.
    """

    async def operation() -> dict[str, Any]:
        schedules = ChargingScheduleRepository(db)
        if include_history:
            history = await schedules.list_for_user(user_id)
            return success(
                [ChargingScheduleResponse.model_validate(item) for item in history]
            )
        if charging_schedule_id is not None:
            schedule = await schedules.get_with_slots(charging_schedule_id)
            if schedule is None:
                raise ResourceNotFoundError("Charging schedule not found")
            await ChargingRequestService(db).get_for_user(schedule.request_id, user_id)
            if (
                charging_request_id is not None
                and schedule.request_id != charging_request_id
            ):
                raise ResourceNotFoundError("Charging schedule not found")
        elif charging_request_id is not None:
            await ChargingRequestService(db).get_for_user(charging_request_id, user_id)
            schedule = await schedules.get_latest_for_request(
                charging_request_id, with_slots=True
            )
            if schedule is None:
                raise ResourceNotFoundError("Charging schedule not found")
        else:
            schedule = await schedules.get_current_for_user(
                user_id, with_slots=True
            )
            if schedule is None:
                raise ResourceNotFoundError(
                    "Bạn chưa có lịch sạc hiện tại."
                )

        payload = ChargingScheduleResponse.model_validate(schedule).model_dump(mode="json")
        active_session = await ChargingSessionRepository(db).get_active_by_schedule(
            schedule.id
        )
        payload["active_session"] = (
            ChargingSessionResponse.model_validate(active_session).model_dump(mode="json")
            if active_session is not None
            else None
        )
        return success(payload)

    return await run_tool(operation)

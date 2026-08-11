import uuid
from typing import Annotated, Any

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.models.schemas.charging_schedule import ChargingScheduleResponse
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.user import UserRepository
from src.services.base import BusinessRuleError, ResourceNotFoundError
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
        return success(ChargingScheduleResponse.model_validate(schedule))

    return await run_tool(operation)


@tool
async def get_charging_schedule(
    charging_request_id: uuid.UUID | None = None,
    charging_schedule_id: uuid.UUID | None = None,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Lấy lịch sạc cụ thể hoặc lịch mới nhất của một yêu cầu sạc.

    Args:
        charging_request_id: ID yêu cầu để lấy lịch mới nhất.
        charging_schedule_id: ID lịch cụ thể. Ưu tiên trường này nếu có.
    """

    async def operation() -> dict[str, Any]:
        if charging_schedule_id is None and charging_request_id is None:
            raise BusinessRuleError(
                "charging_schedule_id hoặc charging_request_id là bắt buộc"
            )

        schedules = ChargingScheduleRepository(db)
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
        else:
            assert charging_request_id is not None
            await ChargingRequestService(db).get_for_user(charging_request_id, user_id)
            schedule = await schedules.get_latest_for_request(
                charging_request_id, with_slots=True
            )
            if schedule is None:
                raise ResourceNotFoundError("Charging schedule not found")

        return success(ChargingScheduleResponse.model_validate(schedule))

    return await run_tool(operation)

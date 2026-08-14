from typing import Annotated, Any, Optional
from uuid import UUID

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.models.schemas.charging_schedule import ChargingScheduleResponse
from src.models.schemas.charging_session import ChargingSessionResponse
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.user import UserRepository
from src.services.base import ResourceNotFoundError, utc_now
from src.services.billing import BillingService
from src.services.charging_request import ChargingRequestService
from src.services.smart_charging import SmartChargingService


@tool
async def optimize_charging_request(
    charging_request_id: UUID,
    idempotency_key: Optional[str] = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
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
        active_session = await ChargingSessionRepository(db).get_active_by_schedule(schedule.id)
        payload["active_session"] = _serialize_active_session(active_session)
        return success(payload)

    return await run_tool(operation)


@tool
async def get_charging_schedule(
    charging_request_id: Optional[UUID] = None,
    charging_schedule_id: Optional[UUID] = None,
    include_history: bool = False,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Lấy toàn bộ lịch hiện tại/sắp tới, lịch cụ thể hoặc lịch sử.

    Args:
        charging_request_id: ID yêu cầu để lấy lịch mới nhất; bỏ trống để lấy
            mọi lịch đang hoạt động hoặc sắp tới thuộc user.
        charging_schedule_id: ID lịch cụ thể. Ưu tiên trường này nếu có.
    """

    async def operation() -> dict[str, Any]:
        schedules = ChargingScheduleRepository(db)
        if include_history:
            history = await schedules.list_for_user(user_id, limit=100)
            return success([await _serialize_schedule(item, db) for item in history])
        if charging_schedule_id is not None:
            schedule = await schedules.get_with_slots(charging_schedule_id)
            if schedule is None:
                raise ResourceNotFoundError("Charging schedule not found")
            await ChargingRequestService(db).get_for_user(schedule.request_id, user_id)
            if charging_request_id is not None and schedule.request_id != charging_request_id:
                raise ResourceNotFoundError("Charging schedule not found")
        elif charging_request_id is not None:
            await ChargingRequestService(db).get_for_user(charging_request_id, user_id)
            schedule = await schedules.get_latest_for_request(charging_request_id, with_slots=True)
            if schedule is None:
                raise ResourceNotFoundError("Charging schedule not found")
        else:
            current = await schedules.list_current_for_user(user_id, utc_now())
            return success([await _serialize_schedule(item, db) for item in current])

        return success(await _serialize_schedule(schedule, db))

    return await run_tool(operation)


async def _serialize_schedule(schedule, db: AsyncSession) -> dict[str, Any]:
    payload = ChargingScheduleResponse.model_validate(schedule).model_dump(mode="json")
    active_session = await ChargingSessionRepository(db).get_active_by_schedule(schedule.id)
    payload["active_session"] = _serialize_active_session(active_session)
    return payload


def _serialize_active_session(active_session) -> dict[str, Any] | None:
    if active_session is None:
        return None
    energy_fee, idle_fee, total = BillingService.calculate(active_session, utc_now())
    payload = ChargingSessionResponse.model_validate(active_session).model_dump(mode="json")
    payload.update(
        estimated_current_total=str(total),
        energy_fee=str(energy_fee),
        idle_fee=str(idle_fee),
    )
    return payload

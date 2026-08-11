import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.db.models.charging_request import ChargingRequestSource, ChargingRequestStatus
from src.models.schemas.charging_request import (
    ChargingRequestCreate,
    ChargingRequestResponse,
)
from src.services.base import utc_now
from src.services.charging_request import ChargingRequestService


@tool
async def create_charging_request(
    vehicle_id: uuid.UUID,
    current_soc: Decimal,
    target_soc: Decimal,
    departure_time: datetime,
    earliest_start_time: datetime | None = None,
    note: str | None = None,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Tạo yêu cầu sạc mới cho xe thuộc user hiện tại.

    Args:
        vehicle_id: ID xe cần sạc.
        current_soc: Phần trăm pin hiện tại, từ 0 đến 100.
        target_soc: Phần trăm pin mục tiêu, lớn hơn current_soc.
        departure_time: Thời điểm xe phải sẵn sàng.
        earliest_start_time: Thời điểm sớm nhất có thể sạc; mặc định là hiện tại.
        note: Ghi chú tùy chọn của user.
    """

    async def operation() -> dict[str, Any]:
        payload = ChargingRequestCreate(
            vehicle_id=vehicle_id,
            current_soc=current_soc,
            target_soc=target_soc,
            earliest_start_time=earliest_start_time or utc_now(),
            departure_time=departure_time,
            note=note,
            source=ChargingRequestSource.CHAT,
        )
        request = await ChargingRequestService(db).create(user_id, payload)
        return success(ChargingRequestResponse.model_validate(request))

    return await run_tool(operation)


@tool
async def get_charging_request(
    charging_request_id: uuid.UUID,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Lấy chi tiết và trạng thái một yêu cầu sạc của user hiện tại.

    Args:
        charging_request_id: ID yêu cầu sạc cần xem.
    """

    async def operation() -> dict[str, Any]:
        request = await ChargingRequestService(db).get_for_user(
            charging_request_id, user_id
        )
        return success(ChargingRequestResponse.model_validate(request))

    return await run_tool(operation)


@tool
async def cancel_charging_request(
    charging_request_id: uuid.UUID,
    *,
    user_id: Annotated[uuid.UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Hủy một yêu cầu sạc thuộc user hiện tại nếu trạng thái cho phép.

    Args:
        charging_request_id: ID yêu cầu sạc cần hủy.
    """

    async def operation() -> dict[str, Any]:
        service = ChargingRequestService(db)
        await service.get_for_user(charging_request_id, user_id)
        request = await service.transition(
            charging_request_id, ChargingRequestStatus.CANCELLED
        )
        return success(ChargingRequestResponse.model_validate(request))

    return await run_tool(operation)

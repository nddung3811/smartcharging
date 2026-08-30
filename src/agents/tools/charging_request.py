from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Optional
from uuid import UUID

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.db.models.charging_request import ChargingRequestSource, ChargingRequestStatus
from src.schemas.charging_request import (
    ChargingRequestCreate,
    ChargingRequestResponse,
    ChargingRequestUpdate,
)
from src.services.base import utc_now
from src.services.charging_request import ChargingRequestService


@tool
async def create_charging_request(
    vehicle_id: UUID,
    current_soc: Decimal,
    target_soc: Decimal,
    departure_time: Optional[datetime] = None,
    charge_immediately: bool = False,
    earliest_start_time: Optional[datetime] = None,
    note: Optional[str] = None,
    origin_latitude: Optional[Decimal] = None,
    origin_longitude: Optional[Decimal] = None,
    location_accuracy_m: Optional[Decimal] = None,
    location_observed_at: Optional[datetime] = None,
    preferred_station_id: Optional[UUID] = None,
    max_search_radius_km: Decimal = Decimal("10"),
    idempotency_key: Optional[str] = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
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
            charge_immediately=charge_immediately,
            note=note,
            origin_latitude=origin_latitude,
            origin_longitude=origin_longitude,
            location_accuracy_m=location_accuracy_m,
            location_observed_at=location_observed_at,
            preferred_station_id=preferred_station_id,
            max_search_radius_km=max_search_radius_km,
            source=ChargingRequestSource.CHAT,
        )
        request = await ChargingRequestService(db).create(
            user_id,
            payload,
            idempotency_key=idempotency_key,
        )
        # Optimization audit uses a separate session with a foreign key to
        # this request, so the request must be durable before the graph moves
        # to recommendation.
        await db.commit()
        return success(ChargingRequestResponse.model_validate(request))

    return await run_tool(operation, session=db)


@tool
async def get_charging_request(
    charging_request_id: UUID,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Lấy chi tiết và trạng thái một yêu cầu sạc của user hiện tại.

    Args:
        charging_request_id: ID yêu cầu sạc cần xem.
    """

    async def operation() -> dict[str, Any]:
        request = await ChargingRequestService(db).get_for_user(charging_request_id, user_id)
        return success(ChargingRequestResponse.model_validate(request))

    return await run_tool(operation)


@tool
async def list_updatable_charging_requests(
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """List non-terminal requests that can be selected for an in-place update."""

    async def operation() -> dict[str, Any]:
        requests = await ChargingRequestService(db).list_for_user(user_id, limit=100)
        editable = {
            ChargingRequestStatus.PENDING,
            ChargingRequestStatus.SCHEDULED,
            ChargingRequestStatus.WAITING,
            ChargingRequestStatus.CHARGING,
        }
        items: list[dict[str, Any]] = []
        now = utc_now()
        ordered = sorted(
            requests,
            key=lambda request: (
                0 if request.status == ChargingRequestStatus.CHARGING else 1,
                -request.created_at.timestamp(),
            ),
        )
        seen_vehicle_ids: set[UUID] = set()
        for request in ordered:
            if request.status not in editable:
                continue
            if request.status != ChargingRequestStatus.CHARGING and request.departure_time <= now:
                continue
            if request.vehicle_id in seen_vehicle_ids:
                continue
            seen_vehicle_ids.add(request.vehicle_id)
            payload = ChargingRequestResponse.model_validate(request).model_dump(mode="json")
            payload["vehicle_model_name"] = request.vehicle.vehicle_model.display_name
            payload["license_plate"] = request.vehicle.license_plate
            items.append(payload)
        return success(items)

    return await run_tool(operation)


@tool
async def update_charging_request(
    charging_request_id: UUID,
    target_soc: Optional[Decimal] = None,
    departure_time: Optional[datetime] = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Update target/deadline on the same request, preserving queue identity."""

    async def operation() -> dict[str, Any]:
        values: dict[str, Any] = {}
        if target_soc is not None:
            values["target_soc"] = target_soc
        if departure_time is not None:
            values["departure_time"] = departure_time
        request = await ChargingRequestService(db).update(
            charging_request_id,
            user_id,
            ChargingRequestUpdate.model_validate(values),
        )
        return success(ChargingRequestResponse.model_validate(request))

    return await run_tool(operation)


@tool
async def cancel_charging_request(
    charging_request_id: UUID,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Hủy một yêu cầu sạc thuộc user hiện tại nếu trạng thái cho phép.

    Args:
        charging_request_id: ID yêu cầu sạc cần hủy.
    """

    async def operation() -> dict[str, Any]:
        service = ChargingRequestService(db)
        request = await service.cancel(charging_request_id, user_id)
        return success(ChargingRequestResponse.model_validate(request))

    return await run_tool(operation)

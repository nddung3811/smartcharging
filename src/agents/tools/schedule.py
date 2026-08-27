from datetime import timedelta
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.db.models.charger import Charger, ChargerConnector
from src.db.models.station import ChargingStation
from src.db.models.vehicle import Vehicle
from src.models.schemas.charging_schedule import ChargingScheduleResponse
from src.models.schemas.charging_session import ChargingSessionResponse
from src.models.schemas.verified_decision import VerifiedOfferResponse
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.user import UserRepository
from src.services.base import ResourceNotFoundError, utc_now
from src.services.billing import BillingService
from src.services.charging_request import ChargingRequestService
from src.services.smart_charging import SmartChargingService
from src.services.verified_decision import VerifiedDecisionService


@tool
async def optimize_charging_request(
    charging_request_id: UUID,
    idempotency_key: str | None = None,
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
        payload["active_session"] = await _serialize_active_session(active_session, db)
        return success(payload)

    return await run_tool(operation)


@tool
async def recommend_verified_charging_request(
    charging_request_id: UUID,
    required_station_id: UUID | None = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Tạo các offer đã được Mapbox + solver M3/M4 xác minh, chưa tự đặt chỗ."""

    async def operation() -> dict[str, Any]:
        current_user = await UserRepository(db).get_active_by_id(user_id)
        if current_user is None:
            raise ResourceNotFoundError("Active user not found")
        request = await ChargingRequestService(db).get_for_user(
            charging_request_id,
            user_id,
        )
        verdict, grounded_message, offers = await VerifiedDecisionService(db).recommend(
            charging_request_id,
            current_user,
            required_station_id=required_station_id,
        )
        return success(
            {
                "request_id": str(charging_request_id),
                "verdict": verdict,
                "grounded_message": grounded_message,
                "offers": [VerifiedOfferResponse.model_validate(item).model_dump(mode="json") for item in offers],
                "decision_engine": "verified_m3_m4",
                "non_binding": True,
                "request_summary": {
                    "status": request.status.value,
                    "current_soc": str(request.current_soc),
                    "target_soc": str(request.target_soc),
                    "departure_time": request.departure_time.isoformat(),
                    "charge_immediately": request.charge_immediately,
                },
            }
        )

    return await run_tool(operation)


@tool
async def get_charging_schedule(
    charging_request_id: UUID | None = None,
    charging_schedule_id: UUID | None = None,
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
            history = await schedules.list_for_user(user_id, limit=10)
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
    payload["active_session"] = await _serialize_active_session(active_session, db)
    return payload


async def _serialize_active_session(active_session, db: AsyncSession) -> dict[str, Any] | None:
    if active_session is None:
        return None
    moment = utc_now()
    energy_fee, idle_fee, total = BillingService.calculate(active_session, moment)
    payload = ChargingSessionResponse.model_validate(active_session).model_dump(mode="json")
    station = await db.get(ChargingStation, active_session.station_id)
    charger = await db.get(Charger, active_session.charger_id)
    connector = await db.get(ChargerConnector, active_session.connector_id)
    vehicle = await db.get(Vehicle, active_session.vehicle_id)
    estimated_completion_at = active_session.charging_completed_at
    if (
        estimated_completion_at is None
        and vehicle is not None
        and active_session.current_soc is not None
        and active_session.current_soc < 100
        and active_session.current_power_kw > 0
    ):
        remaining_grid_kwh = (
            vehicle.battery_capacity_kwh
            * (Decimal("100") - active_session.current_soc)
            / Decimal("100")
            / vehicle.charging_efficiency
        )
        estimated_completion_at = moment + timedelta(
            seconds=float(remaining_grid_kwh / active_session.current_power_kw * 3600)
        )
    pricing = active_session.pricing_snapshot or {}
    payload.update(
        estimated_current_total=str(total),
        energy_fee=str(energy_fee),
        idle_fee=str(idle_fee),
        energy_rate_vnd_per_kwh=str(pricing.get("energy_rate_vnd_per_kwh", "3858")),
        estimated_completion_at=(estimated_completion_at.isoformat() if estimated_completion_at else None),
        station_name=station.name if station else None,
        station_address=station.address if station else None,
        charger_name=(charger.name or charger.code) if charger else None,
        charger_code=charger.code if charger else None,
        connector_number=connector.connector_number if connector else None,
    )
    return payload

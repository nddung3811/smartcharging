import uuid
from datetime import timedelta

from fastapi import APIRouter, Query

from src.api.deps import CurrentUser, DatabaseSession, OperatorUser
from src.db.models.charging_session import ChargingSessionStatus
from src.db.models.user import User
from src.models.schemas.charging_session import (
    ChargingSessionResponse,
    ChargingSessionUpdate,
    LiveChargingSummary,
    PlugInRequest,
    SessionTickRequest,
    UnplugRequest,
)
from src.services.charging_session import ChargingSessionService

router = APIRouter(prefix="/charging-sessions", tags=["Charging Sessions"])


@router.post("/connectors/{connector_id}/plug-in", response_model=ChargingSessionResponse)
async def plug_in(
    connector_id: uuid.UUID,
    payload: PlugInRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return ChargingSessionResponse.model_validate(
        await ChargingSessionService(db).plug_in(connector_id, payload, current_user)
    )


@router.post("/connectors/{connector_id}/unplug", response_model=ChargingSessionResponse)
async def unplug(
    connector_id: uuid.UUID,
    payload: UnplugRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return ChargingSessionResponse.model_validate(
        await ChargingSessionService(db).unplug(connector_id, payload, current_user)
    )


@router.post("/{session_id}/finish", response_model=ChargingSessionResponse)
async def finish_connected_session(
    session_id: uuid.UUID,
    payload: UnplugRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    """End the currently connected full session without exposing a manual form."""

    service = ChargingSessionService(db)
    charging_session = await service.get(session_id)
    if charging_session.status != ChargingSessionStatus.CHARGE_FINISHED:
        from src.services.base import InvalidStateError

        raise InvalidStateError("Only a fully charged session can be finished")
    return ChargingSessionResponse.model_validate(
        await service.unplug(charging_session.connector_id, payload, current_user)
    )


@router.post("/{session_id}/plug-in", response_model=ChargingSessionResponse)
async def plug_in_scheduled_session(
    session_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return ChargingSessionResponse.model_validate(
        await ChargingSessionService(db).plug_scheduled_session(
            session_id, current_user
        )
    )


@router.post("/{session_id}/unplug", response_model=ChargingSessionResponse)
async def unplug_session(
    session_id: uuid.UUID,
    payload: UnplugRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return ChargingSessionResponse.model_validate(
        await ChargingSessionService(db).unplug_session(
            session_id, payload, current_user
        )
    )


@router.post("/{session_id}/operator-finish", response_model=ChargingSessionResponse)
async def operator_finish_connected_session(
    session_id: uuid.UUID,
    payload: UnplugRequest,
    db: DatabaseSession,
    operator: OperatorUser,
):
    service = ChargingSessionService(db)
    charging_session = await service.get(session_id)
    if charging_session.status != ChargingSessionStatus.CHARGE_FINISHED:
        from src.services.base import InvalidStateError

        raise InvalidStateError("Only a fully charged session can be finished")
    vehicle = await service.vehicles.get_by_id(charging_session.vehicle_id)
    if vehicle is None:
        from src.services.base import ResourceNotFoundError

        raise ResourceNotFoundError("Session vehicle not found")
    owner = await service.session.get(User, vehicle.user_id)
    if owner is None:
        from src.services.base import ResourceNotFoundError

        raise ResourceNotFoundError("Session owner not found")
    return ChargingSessionResponse.model_validate(
        await service.unplug(charging_session.connector_id, payload, owner)
    )


@router.post("/{session_id}/tick", response_model=ChargingSessionResponse)
async def simulator_tick(
    session_id: uuid.UUID,
    payload: SessionTickRequest,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return ChargingSessionResponse.model_validate(
        await ChargingSessionService(db).tick(session_id, payload, current_user)
    )


@router.get("/active", response_model=list[ChargingSessionResponse])
async def list_active_sessions(db: DatabaseSession, operator: OperatorUser):
    return [
        ChargingSessionResponse.model_validate(item)
        for item in await ChargingSessionService(db).list_active()
    ]


@router.get("/mine", response_model=list[ChargingSessionResponse])
async def list_my_sessions(db: DatabaseSession, current_user: CurrentUser):
    service = ChargingSessionService(db)
    sessions = await service.list_active()
    owned = []
    for session in sessions:
        if await service.vehicles.get_by_id_for_user(session.vehicle_id, current_user.id):
            owned.append(ChargingSessionResponse.model_validate(session))
    return owned


@router.get("/mine/history", response_model=list[ChargingSessionResponse])
async def list_my_session_history(
    db: DatabaseSession,
    current_user: CurrentUser,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
):
    return [
        ChargingSessionResponse.model_validate(item)
        for item in await ChargingSessionService(db).list_history_for_user(
            current_user.id,
            offset=offset,
            limit=limit,
        )
    ]


@router.get("/{session_id}/summary", response_model=LiveChargingSummary)
async def live_summary(
    session_id: uuid.UUID, db: DatabaseSession, current_user: CurrentUser
):
    service = ChargingSessionService(db)
    session = await service.get(session_id)
    vehicle = await service.vehicles.get_by_id_for_user(session.vehicle_id, current_user.id)
    if vehicle is None:
        from src.services.base import ResourceNotFoundError

        raise ResourceNotFoundError("Charging session not found")
    energy, idle, total = await service.live_total(session_id)
    completion = None
    if session.status.value == "charging" and session.current_power_kw > 0:
        remaining_battery = (
            vehicle.battery_capacity_kwh
            * (100 - (session.current_soc or 0))
            / 100
        )
        hours = remaining_battery / (session.current_power_kw * vehicle.charging_efficiency)
        completion = (session.last_meter_at or session.started_at) + timedelta(
            seconds=float(hours * 3600)
        )
    return LiveChargingSummary(
        session=ChargingSessionResponse.model_validate(session),
        estimated_current_total=total,
        energy_fee=energy,
        idle_fee=idle,
        estimated_completion_at=completion,
    )


@router.get("/{session_id}", response_model=ChargingSessionResponse)
async def get_session(session_id: uuid.UUID, db: DatabaseSession, operator: OperatorUser):
    return ChargingSessionResponse.model_validate(await ChargingSessionService(db).get(session_id))


@router.patch("/{session_id}", response_model=ChargingSessionResponse)
async def remote_update_session(
    session_id: uuid.UUID,
    payload: ChargingSessionUpdate,
    db: DatabaseSession,
    operator: OperatorUser,
):
    return ChargingSessionResponse.model_validate(
        await ChargingSessionService(db).update(session_id, payload)
    )

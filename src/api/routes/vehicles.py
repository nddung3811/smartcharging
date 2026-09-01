import uuid

from fastapi import APIRouter, Query, status

from src.api.deps import CurrentUser, DatabaseSession
from src.schemas.vehicle import VehicleCreate, VehicleResponse, VehicleSocUpdate, VehicleUpdate
from src.services.vehicle import VehicleService

router = APIRouter(prefix="/vehicles", tags=["Vehicles"])


@router.post("", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED)
async def create_vehicle(
    payload: VehicleCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> VehicleResponse:
    vehicle = await VehicleService(db).create(current_user.id, payload)
    return VehicleResponse.model_validate(vehicle)


@router.get("", response_model=list[VehicleResponse])
async def list_vehicles(
    db: DatabaseSession,
    current_user: CurrentUser,
    active_only: bool = True,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
) -> list[VehicleResponse]:
    vehicles = await VehicleService(db).list_for_user(
        current_user.id,
        active_only=active_only,
        offset=offset,
        limit=limit,
    )
    return [VehicleResponse.model_validate(item) for item in vehicles]


@router.get("/{vehicle_id}", response_model=VehicleResponse)
async def get_vehicle(
    vehicle_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> VehicleResponse:
    vehicle = await VehicleService(db).get_for_user(vehicle_id, current_user.id)
    return VehicleResponse.model_validate(vehicle)


@router.patch("/{vehicle_id}", response_model=VehicleResponse)
async def update_vehicle(
    vehicle_id: uuid.UUID,
    payload: VehicleUpdate,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> VehicleResponse:
    vehicle = await VehicleService(db).update(
        vehicle_id, current_user.id, payload
    )
    return VehicleResponse.model_validate(vehicle)


@router.patch("/{vehicle_id}/soc", response_model=VehicleResponse)
async def update_vehicle_soc(
    vehicle_id: uuid.UUID,
    payload: VehicleSocUpdate,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> VehicleResponse:
    vehicle = await VehicleService(db).update_soc(
        vehicle_id, current_user.id, payload
    )
    return VehicleResponse.model_validate(vehicle)

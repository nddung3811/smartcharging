import uuid

from fastapi import APIRouter, status

from src.api.deps import AdminUser, CurrentUser, DatabaseSession, OperatorUser
from src.models.schemas.catalog import (
    CatalogStatusUpdate,
    ChargerTypeCreate,
    ChargerTypeResponse,
    VehicleModelCreate,
    VehicleModelResponse,
)
from src.services.catalog import CatalogService

router = APIRouter(tags=["Catalogs"])


@router.get("/vehicle-models", response_model=list[VehicleModelResponse])
async def list_vehicle_models(db: DatabaseSession, current_user: CurrentUser):
    return [
        VehicleModelResponse.model_validate(item)
        for item in await CatalogService(db).list_vehicle_models()
    ]


@router.post("/vehicle-models", response_model=VehicleModelResponse, status_code=status.HTTP_201_CREATED)
async def create_vehicle_model(payload: VehicleModelCreate, db: DatabaseSession, admin: AdminUser):
    return VehicleModelResponse.model_validate(await CatalogService(db).create_vehicle_model(payload))


@router.patch("/vehicle-models/{model_id}/status", response_model=VehicleModelResponse)
async def set_vehicle_model_status(
    model_id: uuid.UUID, payload: CatalogStatusUpdate, db: DatabaseSession, admin: AdminUser
):
    return VehicleModelResponse.model_validate(
        await CatalogService(db).set_vehicle_status(model_id, payload.status)
    )


@router.get("/charger-types", response_model=list[ChargerTypeResponse])
async def list_charger_types(db: DatabaseSession, operator: OperatorUser):
    return [
        ChargerTypeResponse.model_validate(item)
        for item in await CatalogService(db).list_charger_types()
    ]


@router.post("/charger-types", response_model=ChargerTypeResponse, status_code=status.HTTP_201_CREATED)
async def create_charger_type(payload: ChargerTypeCreate, db: DatabaseSession, admin: AdminUser):
    return ChargerTypeResponse.model_validate(await CatalogService(db).create_charger_type(payload))


@router.patch("/charger-types/{type_id}/status", response_model=ChargerTypeResponse)
async def set_charger_type_status(
    type_id: uuid.UUID, payload: CatalogStatusUpdate, db: DatabaseSession, admin: AdminUser
):
    return ChargerTypeResponse.model_validate(
        await CatalogService(db).set_charger_status(type_id, payload.status)
    )

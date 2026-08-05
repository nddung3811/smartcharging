import uuid

from fastapi import APIRouter, status

from src.api.deps import DatabaseSession, OperatorUser
from src.models.schemas.grid import (
    GridConfigCreate,
    GridConfigResponse,
    GridConfigUpdate,
)
from src.services.grid import GridConfigService

router = APIRouter(prefix="/grid-configs", tags=["Grid"])


@router.get("/active", response_model=GridConfigResponse)
async def get_active_grid_config(
    db: DatabaseSession,
    operator: OperatorUser,
) -> GridConfigResponse:
    return GridConfigResponse.model_validate(await GridConfigService(db).get_active())


@router.post("", response_model=GridConfigResponse, status_code=status.HTTP_201_CREATED)
async def create_grid_config(
    payload: GridConfigCreate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> GridConfigResponse:
    return GridConfigResponse.model_validate(await GridConfigService(db).create(payload))


@router.patch("/{config_id}", response_model=GridConfigResponse)
async def update_grid_config(
    config_id: uuid.UUID,
    payload: GridConfigUpdate,
    db: DatabaseSession,
    operator: OperatorUser,
) -> GridConfigResponse:
    config = await GridConfigService(db).update(config_id, payload)
    return GridConfigResponse.model_validate(config)

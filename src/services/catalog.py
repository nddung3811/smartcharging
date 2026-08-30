import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.catalog import CatalogStatus, ChargerType, VehicleModel
from src.repositories.catalog import ChargerTypeRepository, VehicleModelRepository
from src.schemas.catalog import ChargerTypeCreate, VehicleModelCreate
from src.services.base import ResourceNotFoundError, transaction


class CatalogService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.vehicle_models = VehicleModelRepository(session)
        self.charger_types = ChargerTypeRepository(session)

    async def list_vehicle_models(self) -> list[VehicleModel]:
        return await self.vehicle_models.list_published()

    async def list_charger_types(self) -> list[ChargerType]:
        return await self.charger_types.list_published()

    async def create_vehicle_model(self, payload: VehicleModelCreate) -> VehicleModel:
        async with transaction(self.session):
            values = payload.model_dump()
            values["connector_types"] = [item.value for item in payload.connector_types]
            return await self.vehicle_models.create(values)

    async def create_charger_type(self, payload: ChargerTypeCreate) -> ChargerType:
        async with transaction(self.session):
            values = payload.model_dump()
            values["connector_type"] = payload.connector_type.value
            return await self.charger_types.create(values)

    async def set_vehicle_status(self, model_id: uuid.UUID, status: CatalogStatus) -> VehicleModel:
        async with transaction(self.session):
            model = await self.vehicle_models.get_by_id(model_id)
            if model is None:
                raise ResourceNotFoundError("Vehicle model not found")
            return await self.vehicle_models.update(model, {"status": status})

    async def set_charger_status(self, type_id: uuid.UUID, status: CatalogStatus) -> ChargerType:
        async with transaction(self.session):
            charger_type = await self.charger_types.get_by_id(type_id)
            if charger_type is None:
                raise ResourceNotFoundError("Charger type not found")
            return await self.charger_types.update(charger_type, {"status": status})

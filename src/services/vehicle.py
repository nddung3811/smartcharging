import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.vehicle import Vehicle
from src.models.schemas.vehicle import VehicleCreate, VehicleUpdate
from src.repositories.vehicle import VehicleRepository
from src.services.base import ConflictError, ResourceNotFoundError, transaction


class VehicleService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.vehicles = VehicleRepository(session)

    async def create(self, user_id: uuid.UUID, payload: VehicleCreate) -> Vehicle:
        async with transaction(self.session):
            if payload.license_plate and await self.vehicles.license_plate_exists_for_user(
                user_id, payload.license_plate
            ):
                raise ConflictError("License plate already exists for this user")
            return await self.vehicles.create(
                {"user_id": user_id, **payload.model_dump()}
            )

    async def get_for_user(
        self,
        vehicle_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Vehicle:
        vehicle = await self.vehicles.get_by_id_for_user(vehicle_id, user_id)
        if vehicle is None:
            raise ResourceNotFoundError("Vehicle not found")
        return vehicle

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        active_only: bool = True,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Vehicle]:
        return await self.vehicles.list_by_user(
            user_id,
            active_only=active_only,
            offset=offset,
            limit=limit,
        )

    async def update(
        self,
        vehicle_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: VehicleUpdate,
    ) -> Vehicle:
        async with transaction(self.session):
            vehicle = await self.vehicles.get_by_id_for_user(vehicle_id, user_id)
            if vehicle is None:
                raise ResourceNotFoundError("Vehicle not found")
            values = payload.model_dump(exclude_unset=True)
            license_plate = values.get("license_plate")
            if license_plate and await self.vehicles.license_plate_exists_for_user(
                user_id,
                license_plate,
                exclude_vehicle_id=vehicle_id,
            ):
                raise ConflictError("License plate already exists for this user")
            return await self.vehicles.update(vehicle, values)

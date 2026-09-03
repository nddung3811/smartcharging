import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.vehicle import Vehicle
from src.repositories.base import BaseRepository


class VehicleRepository(BaseRepository[Vehicle]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Vehicle, session)

    async def get_by_id_for_user(
        self,
        vehicle_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Vehicle | None:
        statement = select(Vehicle).where(
            Vehicle.id == vehicle_id,
            Vehicle.user_id == user_id,
        ).options(selectinload(Vehicle.vehicle_model))
        return await self.session.scalar(statement)

    async def get_by_id_for_user_for_update(
        self,
        vehicle_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Vehicle | None:
        """Lock one vehicle so concurrent request creation is serialized."""

        statement = (
            select(Vehicle)
            .where(
                Vehicle.id == vehicle_id,
                Vehicle.user_id == user_id,
            )
            .options(selectinload(Vehicle.vehicle_model))
            .with_for_update()
        )
        return await self.session.scalar(statement)

    async def list_by_user(
        self,
        user_id: uuid.UUID,
        *,
        active_only: bool = True,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Vehicle]:
        statement = select(Vehicle).where(Vehicle.user_id == user_id).options(
            selectinload(Vehicle.vehicle_model)
        )
        if active_only:
            statement = statement.where(Vehicle.is_active.is_(True))
        statement = statement.order_by(Vehicle.created_at.desc()).offset(offset).limit(limit)
        result = await self.session.scalars(statement)
        return list(result.all())

    async def get_by_license_plate(
        self,
        user_id: uuid.UUID,
        license_plate: str,
    ) -> Vehicle | None:
        statement = select(Vehicle).where(
            Vehicle.user_id == user_id,
            func.upper(Vehicle.license_plate) == license_plate.upper(),
        )
        return await self.session.scalar(statement)

    async def license_plate_exists_for_user(
        self,
        user_id: uuid.UUID,
        license_plate: str,
        *,
        exclude_vehicle_id: uuid.UUID | None = None,
    ) -> bool:
        query = select(Vehicle.id).where(
            Vehicle.user_id == user_id,
            func.upper(Vehicle.license_plate) == license_plate.upper(),
        )
        if exclude_vehicle_id is not None:
            query = query.where(Vehicle.id != exclude_vehicle_id)
        return bool(await self.session.scalar(select(query.exists())))

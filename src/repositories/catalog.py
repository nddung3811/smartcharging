import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.catalog import CatalogStatus, ChargerType, VehicleModel
from src.repositories.base import BaseRepository


class VehicleModelRepository(BaseRepository[VehicleModel]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(VehicleModel, session)

    async def list_published(self, manufacturer: str | None = None) -> list[VehicleModel]:
        statement = select(VehicleModel).where(VehicleModel.status == CatalogStatus.PUBLISHED)
        if manufacturer:
            statement = statement.where(VehicleModel.manufacturer == manufacturer)
        result = await self.session.scalars(statement.order_by(VehicleModel.display_name))
        return list(result.all())

    async def get_published(self, model_id: uuid.UUID) -> VehicleModel | None:
        return await self.session.scalar(
            select(VehicleModel).where(
                VehicleModel.id == model_id, VehicleModel.status == CatalogStatus.PUBLISHED
            )
        )


class ChargerTypeRepository(BaseRepository[ChargerType]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ChargerType, session)

    async def list_published(self) -> list[ChargerType]:
        result = await self.session.scalars(
            select(ChargerType)
            .where(ChargerType.status == CatalogStatus.PUBLISHED)
            .order_by(ChargerType.rated_power_kw.desc())
        )
        return list(result.all())

    async def get_published(self, type_id: uuid.UUID) -> ChargerType | None:
        return await self.session.scalar(
            select(ChargerType).where(
                ChargerType.id == type_id, ChargerType.status == CatalogStatus.PUBLISHED
            )
        )

from collections.abc import Mapping, Sequence
from typing import Any, Generic, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.db.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """Các thao tác persistence dùng chung cho SQLAlchemy models."""

    def __init__(self, model: type[ModelT], session: AsyncSession) -> None:
        self.model = model
        self.session = session

    async def get_by_id(self, object_id: Any) -> ModelT | None:
        return await self.session.get(self.model, object_id)

    async def list(
        self,
        *,
        offset: int = 0,
        limit: int = 100,
        filters: Sequence[ColumnElement[bool]] = (),
    ) -> list[ModelT]:
        statement = self._base_select().where(*filters).offset(offset).limit(limit)
        result = await self.session.scalars(statement)
        return list(result.all())

    async def count(
        self,
        *,
        filters: Sequence[ColumnElement[bool]] = (),
    ) -> int:
        statement = select(func.count()).select_from(self.model).where(*filters)
        result = await self.session.scalar(statement)
        return int(result or 0)

    async def create(self, values: Mapping[str, Any]) -> ModelT:
        instance = self.model(**dict(values))
        self.session.add(instance)
        await self.session.flush()
        await self.session.refresh(instance)
        return instance

    async def update(
        self,
        instance: ModelT,
        values: Mapping[str, Any],
    ) -> ModelT:
        for field, value in values.items():
            setattr(instance, field, value)
        await self.session.flush()
        await self.session.refresh(instance)
        return instance

    async def delete(self, instance: ModelT) -> None:
        await self.session.delete(instance)
        await self.session.flush()

    def _base_select(self) -> Select[tuple[ModelT]]:
        return select(self.model)

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.user import User
from src.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(User, session)

    async def get_by_email(self, email: str) -> User | None:
        statement = select(User).where(func.lower(User.email) == email.lower())
        return await self.session.scalar(statement)

    async def email_exists(self, email: str) -> bool:
        statement = select(
            select(User.id)
            .where(func.lower(User.email) == email.lower())
            .exists()
        )
        return bool(await self.session.scalar(statement))

    async def get_active_by_id(self, user_id: uuid.UUID) -> User | None:
        statement = select(User).where(User.id == user_id, User.is_active.is_(True))
        return await self.session.scalar(statement)

    async def list_all(self, *, limit: int = 200) -> list[User]:
        result = await self.session.scalars(
            select(User).order_by(User.created_at.desc()).limit(limit)
        )
        return list(result.all())

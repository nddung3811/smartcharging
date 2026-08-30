import uuid
from datetime import datetime

from sqlalchemy import String, cast, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.notification import Notification
from src.repositories.base import BaseRepository


class NotificationRepository(BaseRepository[Notification]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Notification, session)

    async def get_by_id_for_user(
        self,
        notification_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Notification | None:
        statement = select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
        return await self.session.scalar(statement)

    async def list_by_user(
        self,
        user_id: uuid.UUID,
        *,
        unread_only: bool = False,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Notification]:
        statement = select(Notification).where(Notification.user_id == user_id)
        if unread_only:
            statement = statement.where(Notification.is_read.is_(False))
        statement = (
            statement.order_by(Notification.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def count_unread(self, user_id: uuid.UUID) -> int:
        statement = select(func.count()).select_from(Notification).where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        return int(await self.session.scalar(statement) or 0)

    async def event_exists(
        self,
        user_id: uuid.UUID,
        *,
        event: str,
        entity_key: str,
        entity_id: str,
    ) -> bool:
        statement = (
            select(Notification.id)
            .where(
                Notification.user_id == user_id,
                Notification.payload["event"].astext == event,
                or_(
                    cast(Notification.payload[entity_key].astext, String)
                    == entity_id,
                    cast(
                        Notification.payload["evidence"][entity_key].astext,
                        String,
                    )
                    == entity_id,
                ),
            )
            .limit(1)
        )
        return await self.session.scalar(statement) is not None

    async def mark_as_read(
        self,
        notification: Notification,
        read_at: datetime,
    ) -> Notification:
        return await self.update(
            notification,
            {"is_read": True, "read_at": read_at},
        )

    async def claim_popup(
        self,
        notification_id: uuid.UUID,
        user_id: uuid.UUID,
        shown_at: datetime,
    ) -> bool:
        result = await self.session.execute(
            update(Notification)
            .where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
                Notification.popup_shown_at.is_(None),
            )
            .values(popup_shown_at=shown_at)
            .returning(Notification.id)
        )
        return result.scalar_one_or_none() is not None

    async def mark_all_as_read(
        self,
        user_id: uuid.UUID,
        read_at: datetime,
    ) -> int:
        statement = select(Notification).where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        notifications = list((await self.session.scalars(statement)).all())
        for notification in notifications:
            notification.is_read = True
            notification.read_at = read_at
        await self.session.flush()
        return len(notifications)

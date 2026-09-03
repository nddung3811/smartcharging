import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.notification import Notification
from src.repositories.notification import NotificationRepository
from src.repositories.user import UserRepository
from src.schemas.notification import NotificationCreate
from src.services.base import ResourceNotFoundError, transaction, utc_now
from src.services.notification_rendering import (
    BoundedNotificationRenderer,
    NotificationFactBundle,
)


class NotificationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.notifications = NotificationRepository(session)
        self.users = UserRepository(session)

    async def create(self, payload: NotificationCreate) -> Notification:
        async with transaction(self.session):
            if await self.users.get_by_id(payload.user_id) is None:
                raise ResourceNotFoundError("User not found")
            return await self.notifications.create(payload.model_dump())

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        unread_only: bool = False,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Notification]:
        return await self.notifications.list_by_user(
            user_id,
            unread_only=unread_only,
            offset=offset,
            limit=limit,
        )

    async def count_unread(self, user_id: uuid.UUID) -> int:
        return await self.notifications.count_unread(user_id)

    async def create_once(
        self,
        payload: NotificationCreate,
        *,
        event: str,
        entity_key: str,
        entity_id: str,
    ) -> Notification | None:
        """Create an event notification once for one user/domain entity."""

        async with transaction(self.session):
            if await self.notifications.event_exists(
                payload.user_id,
                event=event,
                entity_key=entity_key,
                entity_id=entity_id,
            ):
                return None
            if await self.users.get_by_id(payload.user_id) is None:
                raise ResourceNotFoundError("User not found")
            return await self.notifications.create(payload.model_dump())

    async def create_from_facts(
        self,
        *,
        user_id: uuid.UUID,
        bundle: NotificationFactBundle,
        renderer: BoundedNotificationRenderer | None = None,
    ) -> Notification | None:
        """Persist one deduplicated notification from domain facts and evidence."""
        rendered = (renderer or BoundedNotificationRenderer()).render(bundle)
        payload = bundle.payload() | {"rendered_by": rendered.rendered_by}
        return await self.create_once(
            NotificationCreate(
                user_id=user_id,
                notification_type=bundle.notification_type,
                title=rendered.title,
                content=rendered.content,
                payload=payload,
            ),
            event=bundle.event,
            entity_key=bundle.entity_key,
            entity_id=bundle.entity_id,
        )

    async def mark_as_read(
        self,
        notification_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Notification:
        async with transaction(self.session):
            notification = await self.notifications.get_by_id_for_user(
                notification_id, user_id
            )
            if notification is None:
                raise ResourceNotFoundError("Notification not found")
            if notification.is_read:
                return notification
            return await self.notifications.mark_as_read(
                notification, utc_now()
            )

    async def mark_all_as_read(self, user_id: uuid.UUID) -> int:
        async with transaction(self.session):
            return await self.notifications.mark_all_as_read(
                user_id, utc_now()
            )

    async def claim_popup(
        self,
        notification_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        async with transaction(self.session):
            return await self.notifications.claim_popup(
                notification_id, user_id, utc_now()
            )

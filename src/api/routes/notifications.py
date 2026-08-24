import uuid

from fastapi import APIRouter, Query

from src.api.deps import CurrentUser, DatabaseSession
from src.models.schemas.common import MessageResponse
from src.models.schemas.notification import NotificationResponse
from src.services.notification import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=list[NotificationResponse])
async def list_notifications(
    db: DatabaseSession,
    current_user: CurrentUser,
    unread_only: bool = False,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
) -> list[NotificationResponse]:
    notifications = await NotificationService(db).list_for_user(
        current_user.id,
        unread_only=unread_only,
        offset=offset,
        limit=limit,
    )
    return [NotificationResponse.model_validate(item) for item in notifications]


@router.get("/unread-count")
async def unread_count(
    db: DatabaseSession,
    current_user: CurrentUser,
) -> dict[str, int]:
    return {"count": await NotificationService(db).count_unread(current_user.id)}


@router.post("/read-all", response_model=MessageResponse)
async def mark_all_read(
    db: DatabaseSession,
    current_user: CurrentUser,
) -> MessageResponse:
    count = await NotificationService(db).mark_all_as_read(current_user.id)
    return MessageResponse(message=f"Marked {count} notifications as read")


@router.post("/{notification_id}/read", response_model=NotificationResponse)
async def mark_read(
    notification_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> NotificationResponse:
    notification = await NotificationService(db).mark_as_read(
        notification_id, current_user.id
    )
    return NotificationResponse.model_validate(notification)


@router.post("/{notification_id}/popup-shown")
async def claim_popup(
    notification_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> dict[str, bool]:
    claimed = await NotificationService(db).claim_popup(
        notification_id, current_user.id
    )
    return {"claimed": claimed}

import uuid
from unittest.mock import AsyncMock

import pytest

from src.db.models.notification import NotificationType
from src.services.notification import NotificationService
from src.services.notification_rendering import BoundedNotificationRenderer, NotificationFactBundle


def _bundle() -> NotificationFactBundle:
    return NotificationFactBundle(
        event="reservation_hold_expiring",
        entity_key="schedule_id",
        entity_id="schedule-1",
        notification_type=NotificationType.SCHEDULE_CHANGED,
        title="Thời gian giữ chỗ sắp hết",
        fallback_content="Bạn còn khoảng 5 phút để check-in tại VinUni.",
        facts={"hold_until": "2026-08-29T10:00:00+00:00", "station": "VinUni"},
        evidence={"schedule_id": "schedule-1"},
    )


def test_renderer_falls_back_when_llm_adds_or_drops_facts() -> None:
    class HallucinatingProvider:
        def select_template(self, bundle):
            del bundle
            return "free_charging"

    rendered = BoundedNotificationRenderer(HallucinatingProvider()).render(_bundle())

    assert rendered.rendered_by == "deterministic"
    assert "5 phút" in rendered.content
    assert "miễn phí" not in rendered.content


def test_renderer_accepts_only_copy_that_preserves_fact_literals() -> None:
    class SafeProvider:
        def select_template(self, bundle):
            del bundle
            return "brief"

    assert BoundedNotificationRenderer(SafeProvider()).render(_bundle()).rendered_by == "bounded_llm"


@pytest.mark.asyncio
async def test_fact_notification_uses_existing_event_recipient_deduplication() -> None:
    service = NotificationService(AsyncMock())
    service.create_once = AsyncMock(return_value=None)
    user_id = uuid.uuid4()

    await service.create_from_facts(user_id=user_id, bundle=_bundle())

    payload = service.create_once.await_args.args[0]
    assert payload.user_id == user_id
    assert payload.payload == {
        "event": "reservation_hold_expiring",
        "schedule_id": "schedule-1",
        "entity_key": "schedule_id",
        "entity_id": "schedule-1",
        "facts": _bundle().facts,
        "evidence": _bundle().evidence,
        "rendered_by": "deterministic",
    }
    assert service.create_once.await_args.kwargs == {
        "event": "reservation_hold_expiring",
        "entity_key": "schedule_id",
        "entity_id": "schedule-1",
    }

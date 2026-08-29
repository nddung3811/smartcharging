"""Bounded presentation of notification facts; never a business decision boundary."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from src.db.models.notification import NotificationType


@dataclass(frozen=True, slots=True)
class NotificationFactBundle:
    """Facts/evidence supplied by domain code for one recipient notification."""

    event: str
    entity_key: str
    entity_id: str
    notification_type: NotificationType
    title: str
    facts: dict[str, Any]
    evidence: dict[str, Any]

    def payload(self) -> dict[str, Any]:
        return {
            "event": self.event,
            "facts": self.facts,
            "evidence": self.evidence,
        }


@dataclass(frozen=True, slots=True)
class RenderedNotification:
    title: str
    content: str
    rendered_by: str


class NotificationCopyProvider(Protocol):
    """Optional LLM boundary: it can only rewrite supplied facts."""

    def render_notification(self, bundle: NotificationFactBundle) -> tuple[str, str]: ...


class BoundedNotificationRenderer:
    """Use an optional copy provider only when its output preserves all facts."""

    def __init__(self, provider: NotificationCopyProvider | None = None) -> None:
        self._provider = provider

    def render(self, bundle: NotificationFactBundle) -> RenderedNotification:
        fallback = self._fallback(bundle)
        if self._provider is None:
            return fallback
        try:
            title, content = self._provider.render_notification(bundle)
        except Exception:
            return fallback
        if not self._preserves_facts(title, content, bundle):
            return fallback
        return RenderedNotification(title=title, content=content, rendered_by="bounded_llm")

    @staticmethod
    def _fallback(bundle: NotificationFactBundle) -> RenderedNotification:
        facts = "; ".join(
            f"{key}: {value}" for key, value in bundle.facts.items() if value is not None
        )
        content = facts or "Hệ thống đã ghi nhận thay đổi. Vui lòng xem chi tiết trong ứng dụng."
        return RenderedNotification(bundle.title, content, "deterministic")

    @staticmethod
    def _preserves_facts(title: str, content: str, bundle: NotificationFactBundle) -> bool:
        if not isinstance(title, str) or not isinstance(content, str) or not title or not content:
            return False
        rendered = f"{title}\n{content}"
        literals = [str(value) for value in bundle.facts.values() if value is not None]
        return all(literal in rendered for literal in literals)

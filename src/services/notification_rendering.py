"""Bounded presentation of notification facts; never a business decision boundary."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

from src.db.models.notification import NotificationType


@dataclass(frozen=True, slots=True)
class NotificationFactBundle:
    """Facts/evidence supplied by domain code for one recipient notification."""

    event: str
    entity_key: str
    entity_id: str
    notification_type: NotificationType
    title: str
    fallback_content: str
    facts: dict[str, Any]
    evidence: dict[str, Any]

    def payload(self) -> dict[str, Any]:
        return {
            "event": self.event,
            self.entity_key: self.entity_id,
            "entity_key": self.entity_key,
            "entity_id": self.entity_id,
            "facts": self.facts,
            "evidence": self.evidence,
        }


@dataclass(frozen=True, slots=True)
class RenderedNotification:
    title: str
    content: str
    rendered_by: str


class NotificationCopyProvider(Protocol):
    """Optional LLM boundary: it can choose a backend-owned presentation only."""

    def select_template(self, bundle: NotificationFactBundle) -> Literal["default", "brief"]: ...


class BoundedNotificationRenderer:
    """Backend interpolates every fact; an LLM may select only a safe template."""

    def __init__(self, provider: NotificationCopyProvider | None = None) -> None:
        self._provider = provider

    def render(self, bundle: NotificationFactBundle) -> RenderedNotification:
        fallback = self._fallback(bundle)
        if self._provider is None:
            return fallback
        try:
            template = self._provider.select_template(bundle)
        except Exception:
            return fallback
        if template not in {"default", "brief"}:
            return fallback
        content = bundle.fallback_content
        if template == "brief":
            content = bundle.fallback_content.split(". ", maxsplit=1)[0] + "."
        return RenderedNotification(bundle.title, content, rendered_by="bounded_llm")

    @staticmethod
    def _fallback(bundle: NotificationFactBundle) -> RenderedNotification:
        return RenderedNotification(bundle.title, bundle.fallback_content, "deterministic")

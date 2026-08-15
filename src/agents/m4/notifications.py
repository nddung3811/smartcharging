"""Deterministic, in-process-only M4.1 notification foundation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from src.agents.m4.contracts import GroundedMessage, OperationsEvent, OperationsEventType


class NotificationType(StrEnum):
    OPERATIONS_ATTENTION = "OPERATIONS_ATTENTION"
    SAFE_FAILURE = "SAFE_FAILURE"


class NotificationSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True, slots=True)
class NotificationRule:
    event_type: OperationsEventType
    status: str
    notification_type: NotificationType
    severity: NotificationSeverity
    requires_user_action: bool


@dataclass(frozen=True, slots=True)
class Notification:
    notification_type: NotificationType
    recipient: str
    channel: str
    event_id: str
    severity: NotificationSeverity
    requires_user_action: bool
    evidence_refs: tuple[object, ...]
    message: GroundedMessage

    def __post_init__(self) -> None:
        if not self.recipient or not self.channel or not self.event_id or not self.evidence_refs:
            raise ValueError("notification identity and evidence must not be empty")

    @property
    def dedup_key(self) -> tuple[str, str, str, NotificationType]:
        return (self.recipient, self.channel, self.event_id, self.notification_type)


class NotificationPolicy:
    """LLM-independent event/status to notification metadata mapping."""

    def __init__(self, rules: tuple[NotificationRule, ...]) -> None:
        keys = [(rule.event_type, rule.status) for rule in rules]
        if len(keys) != len(set(keys)):
            raise ValueError("notification policy rules must be unique by event and status")
        self._rules = {(rule.event_type, rule.status): rule for rule in rules}

    def create(
        self,
        event: OperationsEvent,
        status: str,
        recipient: str,
        channel: str,
        message: GroundedMessage,
    ) -> Notification:
        rule = self._rules.get((event.event_type, status))
        if rule is None:
            raise ValueError("notification event/status is not covered by deterministic policy")
        return Notification(
            rule.notification_type,
            recipient,
            channel,
            event.event_id,
            rule.severity,
            rule.requires_user_action,
            tuple(event.evidence_refs),
            message,
        )


class InMemoryNotificationAdapter:
    """Test/MVP adapter with no runtime dependency or persistence."""

    def __init__(self) -> None:
        self.delivered: list[Notification] = []

    def deliver(self, notification: Notification) -> None:
        self.delivered.append(notification)


class ConsoleNotificationAdapter:
    """MVP console-only adapter; output is the notification side effect."""

    def __init__(self, writer: Callable[[str], None] | None = None) -> None:
        self._writer = print if writer is None else writer

    def deliver(self, notification: Notification) -> None:
        self._writer(notification.message.rendered_message)


@dataclass(slots=True)
class NotificationDispatcher:
    adapter: InMemoryNotificationAdapter | ConsoleNotificationAdapter
    _seen: set[tuple[str, str, str, NotificationType]] = field(default_factory=set)

    def dispatch(self, notification: Notification) -> bool:
        if notification.dedup_key in self._seen:
            return False
        self.adapter.deliver(notification)
        self._seen.add(notification.dedup_key)
        return True

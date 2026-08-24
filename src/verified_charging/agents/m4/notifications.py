"""Deterministic, in-process-only M4.4 proactive notification workflow."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final, Protocol

from src.verified_charging.agents.m4.contracts import (
    EvidenceKind,
    EvidenceRecord,
    EvidenceRef,
    FactualField,
    GroundedMessage,
    GroundedMessageKind,
    NetworkRecommendationEventPayload,
    NumericalField,
    OperationsEvent,
    OperationsEventProducer,
    OperationsEventType,
    RuntimeTransitionEventPayload,
    build_grounded_message,
)
from src.verified_charging.agents.m4.verdict import NetworkVerdict, derive_verdict
from src.verified_charging.network_offers.contracts import OfferReason, OfferStatus


class NotificationError(ValueError):
    """Malformed event, policy, route, message, or delivery result."""


class NotificationType(StrEnum):
    OPERATIONS_ATTENTION = "OPERATIONS_ATTENTION"
    SAFE_FAILURE = "SAFE_FAILURE"


class NotificationSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class NotificationStatus(StrEnum):
    RUNTIME_APPLIED = "RUNTIME_APPLIED"
    RUNTIME_REJECTED = "RUNTIME_REJECTED"
    VERIFIED_FEASIBLE = "VERIFIED_FEASIBLE"
    PROVEN_INFEASIBLE = "PROVEN_INFEASIBLE"
    UNRESOLVED = "UNRESOLVED"


NOTIFICATION_TEMPLATES: Final[dict[NotificationStatus, str]] = {
    NotificationStatus.RUNTIME_APPLIED: "Operational update applied.",
    NotificationStatus.RUNTIME_REJECTED: "Operational update could not be applied. Review is required.",
    NotificationStatus.VERIFIED_FEASIBLE: (
        "A verified, non-binding alternative is available. Fresh acceptance is required before an ActionProposal can be created."
    ),
    NotificationStatus.PROVEN_INFEASIBLE: "The evaluated option was proven infeasible.",
    NotificationStatus.UNRESOLVED: "No verified conclusion is available for this evaluation. Review or retry is required.",
}


class NotificationChannel(StrEnum):
    IN_MEMORY = "in-memory"
    CONSOLE = "console"


class DeliveryOutcomeKind(StrEnum):
    DELIVERED = "DELIVERED"
    DUPLICATE_SUPPRESSED = "DUPLICATE_SUPPRESSED"
    SAFE_FAILURE = "SAFE_FAILURE"


class NotificationStage(StrEnum):
    INPUT = "INPUT"
    EVENT_VALIDATION = "EVENT_VALIDATION"
    POLICY = "POLICY"
    GROUNDED_MESSAGE = "GROUNDED_MESSAGE"
    DISPATCH = "DISPATCH"
    DONE = "DONE"
    SAFE_FAILURE = "SAFE_FAILURE"


MAX_NOTIFICATION_STAGES: Final = len(NotificationStage)


@dataclass(frozen=True, slots=True)
class NotificationRule:
    event_type: OperationsEventType
    status: str
    notification_type: NotificationType
    severity: NotificationSeverity
    requires_user_action: bool
    rule_id: str | None = None

    @property
    def deterministic_rule_id(self) -> str:
        return self.rule_id or f"{self.event_type.value}:{self.status}"


@dataclass(frozen=True, slots=True)
class NotificationPolicyDecision:
    rule_id: str
    status: str
    notification_type: NotificationType
    severity: NotificationSeverity
    requires_user_action: bool


@dataclass(frozen=True, slots=True)
class NotificationRoute:
    recipient: str
    channel: NotificationChannel

    def __post_init__(self) -> None:
        if not self.recipient.strip() or not isinstance(self.channel, NotificationChannel):
            raise NotificationError("notification route requires a recipient and sanctioned channel")


@dataclass(frozen=True, slots=True)
class Notification:
    notification_type: NotificationType
    recipient: str
    channel: str
    event_id: str
    severity: NotificationSeverity
    requires_user_action: bool
    evidence_refs: tuple[EvidenceRef, ...]
    message: GroundedMessage
    policy_rule_id: str = "LEGACY_POLICY_RULE"
    policy_status: str = "LEGACY_STATUS"
    source_sequence_or_version: str = "LEGACY_SOURCE"
    _authority: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self._authority, _NotificationAuthority):
            raise NotificationError("notifications can only be constructed by the trusted event path")
        authority = self._authority
        if authority.event_id != self.event_id or authority.message is not self.message:
            raise NotificationError("notification authority token does not match its content")
        if (
            authority.notification_type is not self.notification_type
            or authority.severity is not self.severity
            or authority.requires_user_action != self.requires_user_action
            or authority.recipient != self.recipient
            or authority.channel != self.channel
            or authority.evidence_refs != self.evidence_refs
            or authority.policy_status != self.policy_status
            or authority.policy_rule_id != self.policy_rule_id
            or authority.source_sequence_or_version != self.source_sequence_or_version
        ):
            raise NotificationError("notification authority token does not match policy or provenance")
        if not self.recipient or not self.channel or not self.event_id or not self.evidence_refs:
            raise NotificationError("notification identity and evidence must not be empty")
        if not isinstance(self.notification_type, NotificationType):
            raise NotificationError("notification type is not approved")
        if not isinstance(self.severity, NotificationSeverity) or not isinstance(self.requires_user_action, bool):
            raise NotificationError("notification policy fields must be typed")
        if self.channel not in {item.value for item in NotificationChannel}:
            raise NotificationError("notification channel is not approved")
        if not self.policy_rule_id or not self.policy_status or not self.source_sequence_or_version:
            raise NotificationError("notification policy and source provenance must not be empty")
        if self.message.evidence_refs != self.evidence_refs:
            raise NotificationError("notification evidence must match its grounded message")
        if any(ref.source_sequence_or_version != self.source_sequence_or_version for ref in self.evidence_refs):
            raise NotificationError("notification evidence must match its exact source version")

    @property
    def dedup_key(self) -> tuple[str, str, str, NotificationType]:
        return (self.recipient, self.channel, self.event_id, self.notification_type)


@dataclass(frozen=True, slots=True)
class DeliveryAuditRecord:
    dedup_key: tuple[str, str, str, NotificationType]
    policy_rule_id: str
    source_sequence_or_version: str


@dataclass(frozen=True, slots=True)
class _NotificationAuthority:
    """Unforgeable-in-practice internal capability binding one rendered notification."""

    event_id: str
    notification_type: NotificationType
    severity: NotificationSeverity
    requires_user_action: bool
    recipient: str
    channel: str
    evidence_refs: tuple[EvidenceRef, ...]
    message: GroundedMessage
    policy_rule_id: str
    policy_status: str
    source_sequence_or_version: str


@dataclass(frozen=True, slots=True)
class NotificationDeliveryResult:
    kind: DeliveryOutcomeKind
    visited_stages: tuple[NotificationStage, ...]
    notification: Notification | None = None
    failure_reason: str | None = None

    def __post_init__(self) -> None:
        if len(self.visited_stages) > MAX_NOTIFICATION_STAGES:
            raise NotificationError("notification workflow exceeded its stage budget")
        if len(self.visited_stages) != len(set(self.visited_stages)):
            raise NotificationError("notification workflow repeated a stage")
        if self.kind is DeliveryOutcomeKind.SAFE_FAILURE and not self.failure_reason:
            raise NotificationError("safe failure requires a reason")
        if self.kind is not DeliveryOutcomeKind.SAFE_FAILURE and self.notification is None:
            raise NotificationError("delivery outcome requires its typed notification")


_MVP_RULES: Final = (
    NotificationRule(
        OperationsEventType.RUNTIME_TRANSITION_RESULT,
        NotificationStatus.RUNTIME_APPLIED.value,
        NotificationType.OPERATIONS_ATTENTION,
        NotificationSeverity.INFO,
        False,
        "M4.4:RUNTIME_APPLIED",
    ),
    NotificationRule(
        OperationsEventType.RUNTIME_TRANSITION_RESULT,
        NotificationStatus.RUNTIME_REJECTED.value,
        NotificationType.SAFE_FAILURE,
        NotificationSeverity.WARNING,
        True,
        "M4.4:RUNTIME_REJECTED",
    ),
    NotificationRule(
        OperationsEventType.NETWORK_RECOMMENDATION_RESULT,
        NotificationStatus.VERIFIED_FEASIBLE.value,
        NotificationType.OPERATIONS_ATTENTION,
        NotificationSeverity.INFO,
        True,
        "M4.4:VERIFIED_ALTERNATIVE",
    ),
    NotificationRule(
        OperationsEventType.NETWORK_RECOMMENDATION_RESULT,
        NotificationStatus.PROVEN_INFEASIBLE.value,
        NotificationType.OPERATIONS_ATTENTION,
        NotificationSeverity.WARNING,
        True,
        "M4.4:PROVEN_INFEASIBLE",
    ),
    NotificationRule(
        OperationsEventType.NETWORK_RECOMMENDATION_RESULT,
        NotificationStatus.UNRESOLVED.value,
        NotificationType.SAFE_FAILURE,
        NotificationSeverity.WARNING,
        True,
        "M4.4:UNRESOLVED",
    ),
)


class NotificationPolicy:
    """LLM-independent typed-event/status policy; the workflow derives status."""

    def __init__(self, rules: tuple[NotificationRule, ...]) -> None:
        keys = [(rule.event_type, rule.status) for rule in rules]
        rule_ids = [rule.deterministic_rule_id for rule in rules]
        if len(keys) != len(set(keys)):
            raise NotificationError("notification policy rules must be unique by event and status")
        if len(rule_ids) != len(set(rule_ids)):
            raise NotificationError("notification policy rule identities must be unique")
        self._rules = {(rule.event_type, rule.status): rule for rule in rules}

    @classmethod
    def mvp(cls) -> NotificationPolicy:
        """Return the closed M4.4 policy for the two sanctioned event types."""
        return cls(_MVP_RULES)

    def decide(self, event: OperationsEvent) -> NotificationPolicyDecision:
        event = validate_operations_event(event)
        status = derive_notification_status(event)
        rule = self._rules.get((event.event_type, status.value))
        if rule is None:
            raise NotificationError("notification event/status is not covered by deterministic policy")
        return NotificationPolicyDecision(
            rule.deterministic_rule_id,
            rule.status,
            rule.notification_type,
            rule.severity,
            rule.requires_user_action,
        )

    def create(
        self,
        event: OperationsEvent,
        status: str,
        recipient: str,
        channel: str,
        message: GroundedMessage,
    ) -> Notification:
        """Compatibility shim; event authority and canonical rendering remain mandatory.

        The legacy status and message arguments are accepted only to preserve the M4.1
        call shape. Status is ignored and derived from the event; a supplied message must
        equal the closed event rendering, so arbitrary prose/evidence cannot be dispatched.
        """
        event = validate_operations_event(event)
        decision = self.decide(event)
        canonical = build_notification_message(event, decision)
        if message != canonical:
            raise NotificationError("caller-supplied grounded message is not the canonical event rendering")
        return _notification_from_decision(event, decision, recipient, channel, canonical)


class NotificationAdapter(Protocol):
    channel: NotificationChannel

    def deliver(self, notification: Notification) -> None:
        """Deliver one already-approved typed notification."""
        ...


class InMemoryNotificationAdapter:
    """Deterministic process-local adapter with no runtime or network dependency."""

    channel = NotificationChannel.IN_MEMORY

    def __init__(self) -> None:
        self.delivered: list[Notification] = []

    def deliver(self, notification: Notification) -> None:
        self.delivered.append(notification)


class ConsoleNotificationAdapter:
    """Console-only adapter; it renders only approved grounded content."""

    channel = NotificationChannel.CONSOLE

    def __init__(self, writer: Callable[[str], None] | None = None) -> None:
        self._writer = print if writer is None else writer

    def deliver(self, notification: Notification) -> None:
        self._writer(notification.message.rendered_message)


@dataclass(slots=True)
class NotificationDispatcher:
    adapter: NotificationAdapter
    _seen: set[tuple[str, str, str, NotificationType]] = field(default_factory=set)
    audit_records: list[DeliveryAuditRecord] = field(default_factory=list)

    def dispatch(self, notification: Notification) -> bool:
        """Deliver once per exact frozen key; failed delivery is never marked seen."""
        if notification.dedup_key in self._seen:
            return False
        self.adapter.deliver(notification)
        self._seen.add(notification.dedup_key)
        self.audit_records.append(
            DeliveryAuditRecord(
                notification.dedup_key,
                notification.policy_rule_id,
                notification.source_sequence_or_version,
            )
        )
        return True


class _Trace:
    def __init__(self) -> None:
        self._stages: list[NotificationStage] = []

    def enter(self, stage: NotificationStage) -> None:
        if stage in self._stages or len(self._stages) >= MAX_NOTIFICATION_STAGES:
            raise NotificationError("notification workflow stage budget exhausted")
        self._stages.append(stage)

    @property
    def stages(self) -> tuple[NotificationStage, ...]:
        return tuple(self._stages)


class ProactiveNotificationService:
    """Bounded event-to-delivery path; notification is its only side effect."""

    def __init__(
        self,
        policy: NotificationPolicy,
        dispatcher: NotificationDispatcher,
    ) -> None:
        self._policy = policy
        self._dispatcher = dispatcher

    def handle(self, event: object, route: NotificationRoute) -> NotificationDeliveryResult:
        trace = _Trace()
        notification: Notification | None = None
        try:
            trace.enter(NotificationStage.INPUT)
            trace.enter(NotificationStage.EVENT_VALIDATION)
            trusted_event = validate_operations_event(event)
            _validate_route_adapter(route, self._dispatcher.adapter)
            trace.enter(NotificationStage.POLICY)
            decision = self._policy.decide(trusted_event)
            trace.enter(NotificationStage.GROUNDED_MESSAGE)
            message = build_notification_message(trusted_event, decision)
            notification = _notification_from_decision(
                trusted_event,
                decision,
                route.recipient,
                route.channel.value,
                message,
            )
            trace.enter(NotificationStage.DISPATCH)
            delivered = self._dispatcher.dispatch(notification)
            trace.enter(NotificationStage.DONE)
            return NotificationDeliveryResult(
                DeliveryOutcomeKind.DELIVERED if delivered else DeliveryOutcomeKind.DUPLICATE_SUPPRESSED,
                trace.stages,
                notification,
            )
        except Exception as error:
            try:
                trace.enter(NotificationStage.SAFE_FAILURE)
            except NotificationError:
                pass
            return NotificationDeliveryResult(
                DeliveryOutcomeKind.SAFE_FAILURE,
                trace.stages,
                notification,
                str(error) or error.__class__.__name__,
            )


def derive_notification_status(event: OperationsEvent) -> NotificationStatus:
    payload = event.authoritative_payload
    if isinstance(payload, RuntimeTransitionEventPayload):
        return NotificationStatus.RUNTIME_APPLIED if payload.applied else NotificationStatus.RUNTIME_REJECTED
    if not isinstance(payload, NetworkRecommendationEventPayload):
        raise NotificationError("unsupported notification event payload")
    verdict = derive_verdict(payload.result)
    return NotificationStatus(verdict.value)


def validate_operations_event(event: object) -> OperationsEvent:
    """Validate provenance and payload coherence before policy or side effects."""
    if not isinstance(event, OperationsEvent):
        raise NotificationError("proactive notification requires a typed OperationsEvent")
    expected_producer: OperationsEventProducer
    expected_payload_type: type[RuntimeTransitionEventPayload] | type[NetworkRecommendationEventPayload]
    if event.event_type is OperationsEventType.RUNTIME_TRANSITION_RESULT:
        expected_producer = OperationsEventProducer.RUNTIME_STATE_MACHINE
        expected_payload_type = RuntimeTransitionEventPayload
    elif event.event_type is OperationsEventType.NETWORK_RECOMMENDATION_RESULT:
        expected_producer = OperationsEventProducer.NETWORK_COORDINATOR
        expected_payload_type = NetworkRecommendationEventPayload
    else:
        raise NotificationError("event type is outside the sanctioned notification surface")
    if event.producer is not expected_producer:
        raise NotificationError("event producer is not trusted for its event type")
    if not isinstance(event.authoritative_payload, expected_payload_type):
        raise NotificationError("event payload does not match its trusted event type")
    expected_kind = (
        EvidenceKind.RUNTIME
        if event.event_type is OperationsEventType.RUNTIME_TRANSITION_RESULT
        else EvidenceKind.VERIFIED_OPTIMIZER
    )
    if any(ref.evidence_kind is not expected_kind for ref in event.evidence_refs):
        raise NotificationError("event evidence kind does not match its authoritative payload")
    if any(ref.source_sequence_or_version != event.source_sequence_or_version for ref in event.evidence_refs):
        raise NotificationError("event evidence does not match its exact source version")
    payload = event.authoritative_payload
    if isinstance(payload, RuntimeTransitionEventPayload):
        if event.station_id != payload.resulting_station_id:
            raise NotificationError("runtime event station does not match its authoritative payload")
        if event.occurred_minute != payload.resulting_current_minute:
            raise NotificationError("runtime event minute does not match its authoritative payload")
    elif isinstance(payload, NetworkRecommendationEventPayload):
        _validate_network_event(event, payload)
    else:
        raise NotificationError("event payload is outside the sanctioned notification surface")
    return event


def build_notification_message(
    event: OperationsEvent,
    decision: NotificationPolicyDecision,
) -> GroundedMessage:
    """Render only deterministic fields copied from the authoritative payload."""
    payload = event.authoritative_payload
    status = NotificationStatus(decision.status)
    template = FactualField("notification_template", NOTIFICATION_TEMPLATES[status])
    if isinstance(payload, RuntimeTransitionEventPayload):
        factual: tuple[FactualField, ...] = (
            template,
            FactualField("event_id", event.event_id),
            FactualField("event_type", event.event_type.value),
            FactualField("station_id", payload.resulting_station_id),
            FactualField("transition_status", decision.status),
            FactualField("failure_code", payload.failure_code.value if payload.failure_code else "NONE"),
        )
        numerical: tuple[NumericalField, ...] = (
            NumericalField("resulting_current_minute", float(payload.resulting_current_minute)),
            NumericalField("resulting_sequence", float(payload.resulting_sequence)),
        )
    else:
        if not isinstance(payload, NetworkRecommendationEventPayload):
            raise NotificationError("unsupported notification event payload")
        verdict = derive_verdict(payload.result)
        summary = {
            NetworkVerdict.VERIFIED_FEASIBLE: "VERIFIED_ALTERNATIVE_AVAILABLE",
            NetworkVerdict.PROVEN_INFEASIBLE: "PROVEN_INFEASIBLE",
            NetworkVerdict.UNRESOLVED: "NO_VERIFIED_CONCLUSION_AVAILABLE",
        }[verdict]
        factual = (
            template,
            FactualField("event_id", event.event_id),
            FactualField("event_type", event.event_type.value),
            FactualField("request_id", event.request_id or "NONE"),
            FactualField("verdict", verdict.value),
            FactualField("notification_summary", summary),
            FactualField("offer_is_binding", False),
            FactualField("requires_fresh_acceptance", verdict is NetworkVerdict.VERIFIED_FEASIBLE),
        )
        numerical = (NumericalField("verified_offer_count", float(len(payload.result.offers))),)
    records = tuple(
        EvidenceRecord(ref, factual if index == 0 else (), numerical if index == 0 else ())
        for index, ref in enumerate(event.evidence_refs)
    )
    return build_grounded_message(GroundedMessageKind.CURRENT_OPERATIONAL_STATUS, records, factual, numerical)


def _notification_from_decision(
    event: OperationsEvent,
    decision: NotificationPolicyDecision,
    recipient: str,
    channel: str,
    message: GroundedMessage,
) -> Notification:
    authority = _NotificationAuthority(
        event.event_id,
        decision.notification_type,
        decision.severity,
        decision.requires_user_action,
        recipient,
        channel,
        event.evidence_refs,
        message,
        decision.rule_id,
        decision.status,
        event.source_sequence_or_version,
    )
    return Notification(
        decision.notification_type,
        recipient,
        channel,
        event.event_id,
        decision.severity,
        decision.requires_user_action,
        event.evidence_refs,
        message,
        decision.rule_id,
        decision.status,
        event.source_sequence_or_version,
        authority,
    )


def _validate_route_adapter(route: NotificationRoute, adapter: NotificationAdapter) -> None:
    if route.channel is not adapter.channel:
        raise NotificationError("notification route channel does not match the approved adapter")


def _validate_network_event(event: OperationsEvent, payload: NetworkRecommendationEventPayload) -> None:
    if not event.request_id:
        raise NotificationError("network recommendation event requires a trusted request identity")
    diagnostics = {item.station_id: item for item in payload.result.diagnostics}
    if len(diagnostics) != len(payload.result.diagnostics):
        raise NotificationError("network recommendation diagnostics must have unique stations")
    _validate_network_result_semantics(payload)
    for offer in payload.result.offers:
        diagnostic = diagnostics.get(offer.station_id)
        assignment = offer.candidate_assignment
        if diagnostic is None or diagnostic.status is not offer.status:
            raise NotificationError("network offer must match one coherent diagnostic")
        if offer.status is not OfferStatus.VERIFIED_FEASIBLE or assignment is None:
            raise NotificationError("ranked network offers must be exact verified offers")
        if assignment.request_id != event.request_id or assignment.station_id != offer.station_id:
            raise NotificationError("network offer identity does not match the event request")
        if not offer.candidate_charging_slices or any(
            item.request_id != event.request_id
            or item.station_id != offer.station_id
            or item.charger_id != assignment.charger_id
            for item in offer.candidate_charging_slices
        ):
            raise NotificationError("network offer allocation does not match the event request")


def _validate_network_result_semantics(payload: NetworkRecommendationEventPayload) -> None:
    """Preserve M3 verdict semantics before policy derivation and rendering."""
    result = payload.result
    proven_reasons = {
        OfferReason.ARRIVAL_NOT_BEFORE_DEADLINE,
        OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
        OfferReason.EXISTING_OBLIGATIONS_INFEASIBLE,
    }
    unresolved_reasons = {
        OfferReason.TIME_LIMIT_UNRESOLVED,
        OfferReason.SOLVER_ERROR,
        OfferReason.INVALID_SOLVER_RESULT,
    }
    for diagnostic in result.diagnostics:
        if diagnostic.status is OfferStatus.PROVEN_INFEASIBLE:
            if diagnostic.reason_code not in proven_reasons:
                raise NotificationError("proven-infeasible diagnostic lacks an authoritative proof reason")
        elif diagnostic.status is OfferStatus.UNRESOLVED:
            if diagnostic.reason_code not in unresolved_reasons:
                raise NotificationError("unresolved diagnostic lacks an unresolved solver reason")
        elif diagnostic.status is not OfferStatus.VERIFIED_FEASIBLE:
            raise NotificationError("network diagnostic status is outside the M3 vocabulary")
    verdict = derive_verdict(result)
    if verdict is NetworkVerdict.PROVEN_INFEASIBLE and not result.diagnostics:
        raise NotificationError("proven-infeasible verdict requires authoritative diagnostics")

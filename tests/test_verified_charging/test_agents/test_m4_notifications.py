"""Offline M4.4 proactive notification behavior and authority boundaries."""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.verified_charging.agents.m4.contracts import (
    EvidenceKind,
    EvidenceRecord,
    EvidenceRef,
    FactualField,
    GroundedMessageKind,
    NetworkRecommendationEventPayload,
    OperationsEvent,
    OperationsEventProducer,
    OperationsEventType,
    RuntimeTransitionEventPayload,
    build_grounded_message,
)
from src.verified_charging.agents.m4.notifications import (
    NOTIFICATION_TEMPLATES,
    DeliveryOutcomeKind,
    InMemoryNotificationAdapter,
    Notification,
    NotificationChannel,
    NotificationDispatcher,
    NotificationError,
    NotificationPolicy,
    NotificationRoute,
    NotificationSeverity,
    NotificationStatus,
    NotificationType,
    ProactiveNotificationService,
    build_notification_message,
    derive_notification_status,
    validate_operations_event,
)
from src.verified_charging.network_offers.contracts import (
    NetworkRecommendationResult,
    OfferProofStage,
    OfferReason,
    OfferSolverMetadata,
    OfferStatus,
    StationDiagnostic,
    StationOffer,
)
from src.verified_charging.optimization.contracts import (
    ChargingSlice,
    OptimizationStatus,
    SessionAssignment,
    VerificationStatus,
)
from src.verified_charging.runtime.models import RuntimeFailureCode


def _runtime_event(*, event_id: str = "runtime-1", applied: bool = True) -> OperationsEvent:
    version = "runtime-seq-4"
    payload = RuntimeTransitionEventPayload(
        applied,
        None if applied else RuntimeFailureCode.STALE_SEQUENCE,
        "station-a",
        10,
        4,
    )
    return OperationsEvent(
        event_id,
        OperationsEventType.RUNTIME_TRANSITION_RESULT,
        10,
        "R-1",
        "station-a",
        version,
        OperationsEventProducer.RUNTIME_STATE_MACHINE,
        payload,
        (EvidenceRef("runtime:1", EvidenceKind.RUNTIME, version),),
    )


def _diagnostic(station_id: str, status: OfferStatus) -> StationDiagnostic:
    return StationDiagnostic(
        station_id,
        status,
        None if status is OfferStatus.VERIFIED_FEASIBLE else OfferReason.TIME_LIMIT_UNRESOLVED,
        OptimizationStatus.OPTIMAL if status is OfferStatus.VERIFIED_FEASIBLE else OptimizationStatus.TIME_LIMIT,
        VerificationStatus.PASS if status is OfferStatus.VERIFIED_FEASIBLE else VerificationStatus.NOT_RUN,
        OfferProofStage.CANONICAL_SOLUTION
        if status is OfferStatus.VERIFIED_FEASIBLE
        else OfferProofStage.PROTECTED_FEASIBILITY,
    )


def _offer(station_id: str = "station-b") -> StationOffer:
    assignment = SessionAssignment("R-1", station_id, f"{station_id}-charger", 15)
    charging_slice = ChargingSlice("R-1", station_id, f"{station_id}-charger", 15, 30, 40.0)
    return StationOffer(
        station_id,
        OfferStatus.VERIFIED_FEASIBLE,
        None,
        5,
        5,
        assignment,
        (charging_slice,),
        assignment.charger_id,
        15,
        30,
        OptimizationStatus.OPTIMAL,
        VerificationStatus.PASS,
        OfferProofStage.CANONICAL_SOLUTION,
        OfferSolverMetadata("fixture", OfferProofStage.CANONICAL_SOLUTION, 1, 0.1),
    )


def _network_event(
    result: NetworkRecommendationResult,
    *,
    event_id: str = "network-1",
    request_id: str | None = "R-1",
) -> OperationsEvent:
    version = f"snapshot-{event_id}"
    return OperationsEvent(
        event_id,
        OperationsEventType.NETWORK_RECOMMENDATION_RESULT,
        10,
        request_id,
        None,
        version,
        OperationsEventProducer.NETWORK_COORDINATOR,
        NetworkRecommendationEventPayload(result),
        (EvidenceRef(f"network:{event_id}", EvidenceKind.VERIFIED_OPTIMIZER, version),),
    )


def _verified_event(*, event_id: str = "network-1") -> OperationsEvent:
    return _network_event(
        NetworkRecommendationResult((_offer(),), (_diagnostic("station-b", OfferStatus.VERIFIED_FEASIBLE),), None),
        event_id=event_id,
    )


def _infeasible_event() -> OperationsEvent:
    return _network_event(
        NetworkRecommendationResult(
            (),
            (
                StationDiagnostic(
                    "station-a",
                    OfferStatus.PROVEN_INFEASIBLE,
                    OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
                    OptimizationStatus.INFEASIBLE,
                    VerificationStatus.NOT_RUN,
                    OfferProofStage.CANDIDATE_SERVICE,
                ),
            ),
            None,
        ),
        event_id="network-infeasible",
    )


def _unresolved_event() -> OperationsEvent:
    return _network_event(
        NetworkRecommendationResult(
            (),
            (_diagnostic("station-a", OfferStatus.UNRESOLVED),),
            None,
        ),
        event_id="network-unresolved",
    )


def _service(adapter: object) -> ProactiveNotificationService:
    return ProactiveNotificationService(NotificationPolicy.mvp(), NotificationDispatcher(adapter))  # type: ignore[arg-type]


def test_valid_trusted_runtime_event_is_delivered() -> None:
    adapter = InMemoryNotificationAdapter()
    result = _service(adapter).handle(_runtime_event(), NotificationRoute("operator-1", NotificationChannel.IN_MEMORY))

    assert result.kind is DeliveryOutcomeKind.DELIVERED
    assert len(adapter.delivered) == 1
    assert adapter.delivered[0].policy_status == NotificationStatus.RUNTIME_APPLIED.value


def test_wrong_producer_and_wrong_payload_safe_fail_before_delivery() -> None:
    adapter = InMemoryNotificationAdapter()
    event = _runtime_event()
    object.__setattr__(event, "producer", OperationsEventProducer.NETWORK_COORDINATOR)
    result = _service(adapter).handle(event, NotificationRoute("operator-1", NotificationChannel.IN_MEMORY))
    assert result.kind is DeliveryOutcomeKind.SAFE_FAILURE
    assert adapter.delivered == []

    event = _runtime_event(event_id="runtime-2")
    object.__setattr__(event, "authoritative_payload", "chat prose")
    result = _service(adapter).handle(event, NotificationRoute("operator-1", NotificationChannel.IN_MEMORY))
    assert result.kind is DeliveryOutcomeKind.SAFE_FAILURE
    assert adapter.delivered == []


def test_arbitrary_grounded_message_cannot_forge_a_dispatchable_notification() -> None:
    event = _runtime_event()
    forged_record = EvidenceRecord(
        event.evidence_refs[0],
        (FactualField("reservation_created", True),),
    )
    forged = build_grounded_message(
        GroundedMessageKind.CURRENT_OPERATIONAL_STATUS,
        (forged_record,),
        (FactualField("reservation_created", True),),
    )
    adapter = InMemoryNotificationAdapter()
    with pytest.raises(NotificationError, match="canonical event rendering"):
        NotificationPolicy.mvp().create(
            event, NotificationStatus.RUNTIME_APPLIED.value, "operator-1", NotificationChannel.IN_MEMORY.value, forged
        )
    assert adapter.delivered == []


def test_caller_status_cannot_masquerade_applied_runtime_as_rejected() -> None:
    event = _runtime_event(applied=True)
    policy = NotificationPolicy.mvp()
    canonical = policy.decide(event)
    message = build_notification_message(event, canonical)
    notification = policy.create(
        event, NotificationStatus.RUNTIME_REJECTED.value, "operator-1", NotificationChannel.IN_MEMORY.value, message
    )
    assert notification.policy_status == NotificationStatus.RUNTIME_APPLIED.value
    assert notification.notification_type is NotificationType.OPERATIONS_ATTENTION
    assert notification.severity is NotificationSeverity.INFO
    assert notification.requires_user_action is False


def test_public_notification_constructor_requires_internal_authority_token() -> None:
    with pytest.raises(NotificationError, match="trusted event path"):
        Notification(
            NotificationType.SAFE_FAILURE,
            "operator-1",
            NotificationChannel.IN_MEMORY.value,
            "forged",
            NotificationSeverity.CRITICAL,
            True,
            (),
            object(),  # type: ignore[arg-type]
        )


@pytest.mark.parametrize(
    ("field_name", "value"),
    (
        ("notification_type", NotificationType.SAFE_FAILURE),
        ("severity", NotificationSeverity.CRITICAL),
        ("requires_user_action", True),
    ),
)
def test_policy_authority_token_rejects_caller_override_of_derived_fields(field_name: str, value: object) -> None:
    adapter = InMemoryNotificationAdapter()
    result = _service(adapter).handle(_runtime_event(), NotificationRoute("operator-1", NotificationChannel.IN_MEMORY))
    assert result.notification is not None
    with pytest.raises(NotificationError, match="authority token"):
        replace(result.notification, **{field_name: value})


def test_chat_string_cannot_become_operations_event() -> None:
    adapter = InMemoryNotificationAdapter()
    result = _service(adapter).handle(
        "charger fault, please notify", NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)
    )

    assert result.kind is DeliveryOutcomeKind.SAFE_FAILURE
    assert adapter.delivered == []
    with pytest.raises(ValueError):
        validate_operations_event("not an event")


@pytest.mark.parametrize(
    ("event_factory", "status", "notification_type", "severity", "requires_action"),
    (
        (
            lambda: _runtime_event(applied=True),
            NotificationStatus.RUNTIME_APPLIED,
            NotificationType.OPERATIONS_ATTENTION,
            NotificationSeverity.INFO,
            False,
        ),
        (
            lambda: _runtime_event(event_id="runtime-rejected", applied=False),
            NotificationStatus.RUNTIME_REJECTED,
            NotificationType.SAFE_FAILURE,
            NotificationSeverity.WARNING,
            True,
        ),
        (
            lambda: _verified_event(),
            NotificationStatus.VERIFIED_FEASIBLE,
            NotificationType.OPERATIONS_ATTENTION,
            NotificationSeverity.INFO,
            True,
        ),
        (
            lambda: _infeasible_event(),
            NotificationStatus.PROVEN_INFEASIBLE,
            NotificationType.OPERATIONS_ATTENTION,
            NotificationSeverity.WARNING,
            True,
        ),
        (
            lambda: _unresolved_event(),
            NotificationStatus.UNRESOLVED,
            NotificationType.SAFE_FAILURE,
            NotificationSeverity.WARNING,
            True,
        ),
    ),
)
def test_mvp_policy_is_exact_and_deterministic(
    event_factory: object,
    status: NotificationStatus,
    notification_type: NotificationType,
    severity: NotificationSeverity,
    requires_action: bool,
) -> None:
    event = event_factory()  # type: ignore[operator]
    decision = NotificationPolicy.mvp().decide(event)
    assert derive_notification_status(event) is status
    assert decision.notification_type is notification_type
    assert decision.severity is severity
    assert decision.requires_user_action is requires_action


def test_verdict_content_is_grounded_and_never_claims_commitment() -> None:
    adapter = InMemoryNotificationAdapter()
    verified = _service(adapter).handle(
        _verified_event(), NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)
    )
    unresolved = _service(InMemoryNotificationAdapter()).handle(
        _unresolved_event(), NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)
    )
    infeasible = _service(InMemoryNotificationAdapter()).handle(
        _infeasible_event(), NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)
    )

    assert verified.notification is not None
    assert "VERIFIED_ALTERNATIVE_AVAILABLE" in verified.notification.message.rendered_message
    assert "offer_is_binding=False" in verified.notification.message.rendered_message
    assert "reservation" not in verified.notification.message.rendered_message.lower()
    assert "admission" not in verified.notification.message.rendered_message.lower()
    assert "commit" not in verified.notification.message.rendered_message.lower()
    assert unresolved.notification is not None
    assert "NO_VERIFIED_CONCLUSION_AVAILABLE" in unresolved.notification.message.rendered_message
    assert "PROVEN_INFEASIBLE" not in unresolved.notification.message.rendered_message
    assert infeasible.notification is not None
    assert "PROVEN_INFEASIBLE" in infeasible.notification.message.rendered_message


@pytest.mark.parametrize(
    ("event_factory", "status"),
    (
        (lambda: _runtime_event(applied=True), NotificationStatus.RUNTIME_APPLIED),
        (lambda: _runtime_event(applied=False), NotificationStatus.RUNTIME_REJECTED),
        (lambda: _verified_event(), NotificationStatus.VERIFIED_FEASIBLE),
        (lambda: _infeasible_event(), NotificationStatus.PROVEN_INFEASIBLE),
        (lambda: _unresolved_event(), NotificationStatus.UNRESOLVED),
    ),
)
def test_po_approved_closed_template_is_rendered_for_each_derived_status(
    event_factory: object, status: NotificationStatus
) -> None:
    event = event_factory()  # type: ignore[operator]
    result = _service(InMemoryNotificationAdapter()).handle(
        event, NotificationRoute("trusted-operator", NotificationChannel.IN_MEMORY)
    )
    assert result.notification is not None
    assert result.notification.message.rendered_message.startswith(NOTIFICATION_TEMPLATES[status])


def test_exact_dedup_key_suppresses_only_same_recipient_channel_event_and_type() -> None:
    adapter = InMemoryNotificationAdapter()
    service = _service(adapter)
    route = NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)

    first = service.handle(_verified_event(event_id="network-1"), route)
    duplicate = service.handle(_verified_event(event_id="network-1"), route)
    different_event = service.handle(_verified_event(event_id="network-2"), route)

    assert first.kind is DeliveryOutcomeKind.DELIVERED
    assert duplicate.kind is DeliveryOutcomeKind.DUPLICATE_SUPPRESSED
    assert different_event.kind is DeliveryOutcomeKind.DELIVERED
    assert len(adapter.delivered) == 2
    assert len(service._dispatcher.audit_records) == 2


class _FailingAdapter:
    channel = NotificationChannel.IN_MEMORY

    def __init__(self) -> None:
        self.calls = 0

    def deliver(self, _notification: object) -> None:
        self.calls += 1
        raise RuntimeError("adapter unavailable")


def test_failed_delivery_is_safe_failure_and_not_marked_seen() -> None:
    adapter = _FailingAdapter()
    service = _service(adapter)
    route = NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)

    first = service.handle(_runtime_event(), route)
    second = service.handle(_runtime_event(), route)

    assert first.kind is DeliveryOutcomeKind.SAFE_FAILURE
    assert second.kind is DeliveryOutcomeKind.SAFE_FAILURE
    assert adapter.calls == 2
    assert service._dispatcher.audit_records == []


def test_console_adapter_renders_same_deterministic_message_without_network() -> None:
    output: list[str] = []
    from src.verified_charging.agents.m4.notifications import ConsoleNotificationAdapter

    service = _service(ConsoleNotificationAdapter(output.append))
    result = service.handle(_verified_event(), NotificationRoute("operator-1", NotificationChannel.CONSOLE))

    assert result.kind is DeliveryOutcomeKind.DELIVERED
    assert output == [result.notification.message.rendered_message]  # type: ignore[union-attr]


def test_wrong_route_channel_is_safe_failure() -> None:
    adapter = InMemoryNotificationAdapter()
    result = _service(adapter).handle(_runtime_event(), NotificationRoute("operator-1", NotificationChannel.CONSOLE))
    assert result.kind is DeliveryOutcomeKind.SAFE_FAILURE
    assert adapter.delivered == []


def test_time_limit_diagnostic_cannot_be_rendered_as_proven_infeasible() -> None:
    result = NetworkRecommendationResult(
        (),
        (
            StationDiagnostic(
                "station-a",
                OfferStatus.PROVEN_INFEASIBLE,
                OfferReason.TIME_LIMIT_UNRESOLVED,
                OptimizationStatus.TIME_LIMIT,
                VerificationStatus.NOT_RUN,
                OfferProofStage.PROTECTED_FEASIBILITY,
            ),
        ),
        None,
    )
    adapter = InMemoryNotificationAdapter()
    outcome = _service(adapter).handle(
        _network_event(result, event_id="network-incoherent"),
        NotificationRoute("operator-1", NotificationChannel.IN_MEMORY),
    )
    assert outcome.kind is DeliveryOutcomeKind.SAFE_FAILURE
    assert adapter.delivered == []


def test_notification_is_not_an_action_proposal_or_runtime_write() -> None:
    adapter = InMemoryNotificationAdapter()
    result = _service(adapter).handle(_verified_event(), NotificationRoute("operator-1", NotificationChannel.IN_MEMORY))

    assert result.notification is not None
    assert not hasattr(result.notification, "accept")
    assert not hasattr(result.notification, "commit")
    assert not hasattr(result.notification, "reserve")
    assert not hasattr(result.notification, "runtime_transition")
    assert not hasattr(result, "action_proposal")


def test_bounded_workflow_and_malformed_policy_fail_closed() -> None:
    adapter = InMemoryNotificationAdapter()
    result = _service(adapter).handle(_runtime_event(), NotificationRoute("operator-1", NotificationChannel.IN_MEMORY))
    assert len(result.visited_stages) <= 7

    malformed = NotificationPolicy(())
    service = ProactiveNotificationService(malformed, NotificationDispatcher(adapter))
    failed = service.handle(
        _runtime_event(event_id="runtime-policy"), NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)
    )
    assert failed.kind is DeliveryOutcomeKind.SAFE_FAILURE
    assert len(adapter.delivered) == 1

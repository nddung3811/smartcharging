from __future__ import annotations

from copy import deepcopy

import pytest

from src.agents.m4.contracts import (
    ActionProposal,
    AgentFoundationError,
    AgentWorkingState,
    ConstraintStrength,
    EvidenceKind,
    EvidenceRecord,
    EvidenceRef,
    FactualField,
    GroundedConstraint,
    GroundedMessage,
    GroundedMessageKind,
    NetworkRecommendationEventPayload,
    NumericalField,
    OfferIdentity,
    OperationsEvent,
    OperationsEventProducer,
    OperationsEventType,
    RuntimeTransitionEventPayload,
    ToolArgument,
    ToolCallProposal,
    VerifiedAllocation,
    VerifiedAllocationEvidence,
    WorkflowStage,
    build_grounded_message,
    create_action_proposal,
)
from src.agents.m4.notifications import (
    InMemoryNotificationAdapter,
    NotificationDispatcher,
    NotificationPolicy,
    NotificationRule,
    NotificationSeverity,
    NotificationType,
)
from src.agents.m4.policy import ToolDefinition, ToolPolicy
from src.agents.m4.provider import AgentPrompt, AgentResponse, ScriptedLLM
from src.agents.m4.workflow import (
    OperationFingerprint,
    RetryPolicy,
    WorkflowBudget,
    WorkflowFailureKind,
    WorkflowOutcomeKind,
)
from src.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.network_offers.contracts import NetworkRecommendationResult, OfferStatus
from src.optimization.contracts import ChargingSlice, SessionAssignment
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    StationRuntimeState,
)


def _runtime_evidence() -> EvidenceRecord:
    return EvidenceRecord(
        EvidenceRef("runtime-1", EvidenceKind.RUNTIME, "sequence-4"),
        (FactualField("station_id", "station-a"),),
        (NumericalField("remaining_energy_kwh", 7.5),),
    )


def _verified_evidence() -> EvidenceRecord:
    return EvidenceRecord(
        EvidenceRef("offer-1", EvidenceKind.VERIFIED_OPTIMIZER, "snapshot-10"),
        (FactualField("station_id", "station-b"),),
        (NumericalField("completion_minute", 30.0),),
        VerifiedAllocationEvidence(OfferIdentity("request-1", "station-b", "offer-1"), _allocation().fingerprint),
    )


def _event() -> OperationsEvent:
    runtime = _runtime_evidence()
    return OperationsEvent(
        "event-1",
        OperationsEventType.RUNTIME_TRANSITION_RESULT,
        10,
        "request-1",
        "station-a",
        "sequence-4",
        OperationsEventProducer.RUNTIME_STATE_MACHINE,
        RuntimeTransitionEventPayload(True, None, "station-a", 10, 4),
        (runtime.reference,),
    )


def _runtime_message() -> GroundedMessage:
    record = _runtime_evidence()
    return build_grounded_message(
        GroundedMessageKind.CURRENT_OPERATIONAL_STATUS,
        (record,),
        (FactualField("station_id", "station-a"),),
        (NumericalField("remaining_energy_kwh", 7.5),),
    )


def _policy(calls: list[str]) -> ToolPolicy:
    def validate(arguments: tuple[ToolArgument, ...]) -> bool:
        return arguments == (ToolArgument("request_id", "request-1"),)

    def execute(_arguments: tuple[ToolArgument, ...]) -> str:
        calls.append("ran")
        return "ok"

    return ToolPolicy((ToolDefinition("read_snapshot", frozenset({WorkflowStage.OBSERVE}), validate, execute),))


def _allocation() -> VerifiedAllocation:
    return VerifiedAllocation(
        (SessionAssignment("request-1", "station-b", "charger-1", 15),),
        (ChargingSlice("request-1", "station-b", "charger-1", 15, 30, 30.0),),
    )


def _proposal(current_minute: int = 10) -> ActionProposal:
    return create_action_proposal(
        "proposal-1",
        OfferIdentity("request-1", "station-b", "offer-1"),
        10,
        "snapshot-10",
        _allocation(),
        (_verified_evidence(),),
        20,
        current_minute,
    )


def test_non_allowlisted_tool_is_rejected_before_execution() -> None:
    calls: list[str] = []
    policy = _policy(calls)
    proposal = ToolCallProposal("unknown", (), WorkflowStage.OBSERVE)

    assert not policy.evaluate(proposal).allowed
    with pytest.raises(PermissionError):
        policy.execute(proposal)
    assert calls == []


def test_malformed_tool_arguments_are_rejected_before_execution() -> None:
    calls: list[str] = []
    policy = _policy(calls)
    proposal = ToolCallProposal("read_snapshot", (ToolArgument("request_id", 7),), WorkflowStage.OBSERVE)

    assert not policy.evaluate(proposal).allowed
    assert calls == []


def test_invalid_workflow_transition_is_rejected_before_execution() -> None:
    calls: list[str] = []
    policy = _policy(calls)
    proposal = ToolCallProposal("read_snapshot", (ToolArgument("request_id", "request-1"),), WorkflowStage.PROPOSE)

    assert policy.evaluate(proposal).reason == "tool is not allowed from this workflow stage"
    assert calls == []


def test_runtime_transition_tools_are_denied() -> None:
    policy = _policy([])
    proposal = ToolCallProposal("VehicleDeparted", (), WorkflowStage.OBSERVE)

    assert policy.evaluate(proposal).reason == "runtime write tools are forbidden"


def test_bounded_retry_terminates_after_explicit_budget() -> None:
    fingerprint = OperationFingerprint("read_snapshot", ())
    policy = RetryPolicy(frozenset({WorkflowFailureKind.TRANSIENT_TOOL_FAILURE}))
    budget = WorkflowBudget(1)

    first = policy.decide(budget, 0, WorkflowFailureKind.TRANSIENT_TOOL_FAILURE, fingerprint, fingerprint)
    exhausted = policy.decide(budget, 1, WorkflowFailureKind.TRANSIENT_TOOL_FAILURE, fingerprint, fingerprint)

    assert first.kind is WorkflowOutcomeKind.RETRY_SCHEDULED
    assert exhausted.kind is WorkflowOutcomeKind.EXHAUSTED


def test_proven_infeasible_is_never_retryable() -> None:
    fingerprint = OperationFingerprint("recommend", ())
    outcome = RetryPolicy(frozenset({WorkflowFailureKind.PROVEN_INFEASIBLE})).decide(
        WorkflowBudget(2), 0, WorkflowFailureKind.PROVEN_INFEASIBLE, fingerprint, fingerprint
    )

    assert outcome.kind is WorkflowOutcomeKind.SAFE_FAILURE


def test_retry_cannot_alter_hard_constraints() -> None:
    original = OperationFingerprint(
        "recommend",
        (GroundedConstraint("allowed_station_ids", ("A",), ConstraintStrength.HARD),),
    )
    changed = OperationFingerprint(
        "recommend",
        (GroundedConstraint("allowed_station_ids", ("B",), ConstraintStrength.HARD),),
    )
    outcome = RetryPolicy(frozenset({WorkflowFailureKind.TRANSIENT_TOOL_FAILURE})).decide(
        WorkflowBudget(2), 0, WorkflowFailureKind.TRANSIENT_TOOL_FAILURE, original, changed
    )

    assert outcome.kind is WorkflowOutcomeKind.SAFE_FAILURE


def test_unsupported_numerical_fact_is_rejected_from_grounded_message() -> None:
    with pytest.raises(AgentFoundationError, match="unsupported numerical"):
        build_grounded_message(
            GroundedMessageKind.EXPLANATION,
            (_runtime_evidence(),),
            numerical_fields=(NumericalField("completion_minute", 25.0),),
        )


def test_direct_grounded_message_rejects_rendered_number_mismatch() -> None:
    evidence = EvidenceRecord(
        EvidenceRef("completion-1", EvidenceKind.RUNTIME, "sequence-4"),
        numerical_fields=(NumericalField("completion_minute", 80.0),),
    )

    with pytest.raises(AgentFoundationError, match="canonical evidence rendering"):
        GroundedMessage(
            GroundedMessageKind.EXPLANATION,
            (evidence.reference,),
            EvidenceKind.RUNTIME,
            (),
            (NumericalField("completion_minute", 80.0),),
            "completion_minute=90.0",
            (evidence,),
        )


def test_direct_grounded_message_rejects_unsupported_rendered_numerical_claim() -> None:
    evidence = EvidenceRecord(
        EvidenceRef("completion-1", EvidenceKind.RUNTIME, "sequence-4"),
        numerical_fields=(NumericalField("completion_minute", 80.0),),
    )

    with pytest.raises(AgentFoundationError, match="canonical evidence rendering"):
        GroundedMessage(
            GroundedMessageKind.EXPLANATION,
            (evidence.reference,),
            EvidenceKind.RUNTIME,
            (),
            (NumericalField("completion_minute", 80.0),),
            "completion_minute=80.0; extra_count=1",
            (evidence,),
        )


def test_counterfactual_evidence_cannot_masquerade_as_runtime_truth() -> None:
    counterfactual = EvidenceRecord(
        EvidenceRef("counter-1", EvidenceKind.COUNTERFACTUAL, "scenario-1"),
        (FactualField("station_id", "station-z"),),
    )

    with pytest.raises(AgentFoundationError, match="counterfactual"):
        build_grounded_message(
            GroundedMessageKind.CURRENT_OPERATIONAL_STATUS,
            (counterfactual,),
            (FactualField("station_id", "station-z"),),
        )


def test_stale_or_invalid_evidence_cannot_create_action_proposal() -> None:
    with pytest.raises(AgentFoundationError, match="stale"):
        _proposal(current_minute=20)
    with pytest.raises(AgentFoundationError, match="VERIFIED_OPTIMIZER"):
        create_action_proposal(
            "proposal-2",
            OfferIdentity("request-1", "station-b", "offer-2"),
            10,
            "snapshot-10",
            _allocation(),
            (_runtime_evidence(),),
            20,
            10,
        )


def test_direct_action_proposal_rejects_wrong_request_or_station_allocation() -> None:
    evidence = _verified_evidence()
    identity = OfferIdentity("request-1", "station-b", "offer-1")
    wrong_request = VerifiedAllocation(
        (SessionAssignment("request-999", "station-b", "charger-1", 15),),
        (ChargingSlice("request-999", "station-b", "charger-1", 15, 30, 30.0),),
    )
    wrong_station = VerifiedAllocation(
        (SessionAssignment("request-1", "station-z", "charger-1", 15),),
        (ChargingSlice("request-1", "station-z", "charger-1", 15, 30, 30.0),),
    )

    for allocation in (wrong_request, wrong_station):
        with pytest.raises(AgentFoundationError, match="allocation"):
            ActionProposal(
                "proposal-direct",
                "request-1",
                identity,
                10,
                "snapshot-10",
                allocation,
                (evidence.reference,),
                OfferStatus.VERIFIED_FEASIBLE,
                20,
                10,
                (evidence,),
            )


def test_direct_action_proposal_rejects_unrelated_allocation_evidence() -> None:
    evidence = _verified_evidence()
    altered = VerifiedAllocation(
        (SessionAssignment("request-1", "station-b", "charger-2", 15),),
        (ChargingSlice("request-1", "station-b", "charger-2", 15, 30, 30.0),),
    )

    with pytest.raises(AgentFoundationError, match="match VERIFIED_OPTIMIZER evidence"):
        ActionProposal(
            "proposal-direct",
            "request-1",
            OfferIdentity("request-1", "station-b", "offer-1"),
            10,
            "snapshot-10",
            altered,
            (evidence.reference,),
            OfferStatus.VERIFIED_FEASIBLE,
            20,
            10,
            (evidence,),
        )


def test_direct_action_proposal_enforces_currency_and_later_staleness() -> None:
    evidence = _verified_evidence()
    identity = OfferIdentity("request-1", "station-b", "offer-1")

    with pytest.raises(AgentFoundationError, match="current at its validated minute"):
        ActionProposal(
            "expired",
            "request-1",
            identity,
            10,
            "snapshot-10",
            _allocation(),
            (evidence.reference,),
            OfferStatus.VERIFIED_FEASIBLE,
            20,
            20,
            (evidence,),
        )
    proposal = ActionProposal(
        "current",
        "request-1",
        identity,
        10,
        "snapshot-10",
        _allocation(),
        (evidence.reference,),
        OfferStatus.VERIFIED_FEASIBLE,
        20,
        19,
        (evidence,),
    )

    assert not proposal.is_stale(19, "snapshot-10")
    assert proposal.is_stale(20)
    assert proposal.is_stale(19, "snapshot-11")


def test_duplicate_event_notification_is_delivered_once_per_process() -> None:
    event = _event()
    message = _runtime_message()
    adapter = InMemoryNotificationAdapter()
    dispatcher = NotificationDispatcher(adapter)
    policy = NotificationPolicy(
        (
            NotificationRule(
                OperationsEventType.RUNTIME_TRANSITION_RESULT,
                "ATTENTION",
                NotificationType.OPERATIONS_ATTENTION,
                NotificationSeverity.WARNING,
                True,
            ),
        )
    )
    notification = policy.create(event, "ATTENTION", "operator-1", "console", message)

    assert dispatcher.dispatch(notification)
    assert not dispatcher.dispatch(notification)
    assert len(adapter.delivered) == 1


def test_llm_cannot_override_notification_severity() -> None:
    event = _event()
    policy = NotificationPolicy(
        (
            NotificationRule(
                OperationsEventType.RUNTIME_TRANSITION_RESULT,
                "ATTENTION",
                NotificationType.OPERATIONS_ATTENTION,
                NotificationSeverity.CRITICAL,
                True,
            ),
        )
    )

    notification = policy.create(event, "ATTENTION", "operator-1", "console", _runtime_message())

    assert notification.severity is NotificationSeverity.CRITICAL
    assert notification.requires_user_action


def test_notification_has_no_runtime_mutation_input_or_effect() -> None:
    event = _event()
    snapshot = StationRuntimeState(
        10,
        Station("station-a", 100.0, [Charger("charger-1", ConnectorType.CCS2, 60.0, ChargerStatus.AVAILABLE)]),
        (),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )
    before = deepcopy(snapshot)
    adapter = InMemoryNotificationAdapter()
    policy = NotificationPolicy(
        (
            NotificationRule(
                OperationsEventType.RUNTIME_TRANSITION_RESULT,
                "ATTENTION",
                NotificationType.OPERATIONS_ATTENTION,
                NotificationSeverity.INFO,
                False,
            ),
        )
    )

    NotificationDispatcher(adapter).dispatch(
        policy.create(event, "ATTENTION", "operator-1", "console", _runtime_message())
    )

    assert snapshot == before
    assert len(adapter.delivered) == 1


def test_working_memory_cannot_store_authoritative_runtime_payload() -> None:
    state = AgentWorkingState(
        "inspect request",
        (GroundedConstraint("preferred_station_id", "station-a", ConstraintStrength.PREFERENCE),),
        None,
        _runtime_evidence().reference,
        None,
    )

    assert not hasattr(state, "runtime_state")
    assert state.latest_referenced_result is not None


def test_event_type_payload_and_trusted_producer_are_validated() -> None:
    runtime = _runtime_evidence()
    with pytest.raises(AgentFoundationError, match="allowlisted"):
        OperationsEvent(  # type: ignore[arg-type]
            "bad-type",
            "UNTRUSTED_MONITOR",
            1,
            None,
            None,
            "v1",
            OperationsEventProducer.RUNTIME_STATE_MACHINE,
            RuntimeTransitionEventPayload(True, None, "station-a", 1, 1),
            (runtime.reference,),
        )
    with pytest.raises(AgentFoundationError, match="defined contract"):
        OperationsEvent(
            "bad-payload",
            OperationsEventType.RUNTIME_TRANSITION_RESULT,
            1,
            None,
            None,
            "v1",
            OperationsEventProducer.RUNTIME_STATE_MACHINE,
            (),  # type: ignore[arg-type]
            (runtime.reference,),
        )
    with pytest.raises(AgentFoundationError, match="not trusted"):
        OperationsEvent(
            "bad-producer",
            OperationsEventType.RUNTIME_TRANSITION_RESULT,
            1,
            None,
            None,
            "v1",
            OperationsEventProducer.NETWORK_COORDINATOR,
            RuntimeTransitionEventPayload(True, None, "station-a", 1, 1),
            (runtime.reference,),
        )


def test_operations_event_rejects_mutable_or_wrong_payload_and_preserves_typed_payload() -> None:
    runtime = _runtime_evidence()
    with pytest.raises(AgentFoundationError, match="defined contract"):
        OperationsEvent(
            "mutable",
            OperationsEventType.RUNTIME_TRANSITION_RESULT,
            1,
            None,
            None,
            "v1",
            OperationsEventProducer.RUNTIME_STATE_MACHINE,
            {"transition_result": []},
            (runtime.reference,),  # type: ignore[arg-type]
        )
    with pytest.raises(AgentFoundationError, match="defined contract"):
        OperationsEvent(
            "list",
            OperationsEventType.RUNTIME_TRANSITION_RESULT,
            1,
            None,
            None,
            "v1",
            OperationsEventProducer.RUNTIME_STATE_MACHINE,
            [],  # type: ignore[arg-type]
            (runtime.reference,),
        )
    payload = RuntimeTransitionEventPayload(True, None, "station-a", 10, 4)
    event = OperationsEvent(
        "typed",
        OperationsEventType.RUNTIME_TRANSITION_RESULT,
        10,
        "request-1",
        "station-a",
        "v1",
        OperationsEventProducer.RUNTIME_STATE_MACHINE,
        payload,
        (runtime.reference,),
    )

    assert event.authoritative_payload == payload
    with pytest.raises(AttributeError):
        event.authoritative_payload.resulting_station_id = "station-z"  # type: ignore[misc]
    network_event = OperationsEvent(
        "network-typed",
        OperationsEventType.NETWORK_RECOMMENDATION_RESULT,
        10,
        "request-1",
        None,
        "snapshot-10",
        OperationsEventProducer.NETWORK_COORDINATOR,
        NetworkRecommendationEventPayload(NetworkRecommendationResult((), (), None)),
        (runtime.reference,),
    )

    assert isinstance(network_event.authoritative_payload, NetworkRecommendationEventPayload)


def test_scripted_llm_is_provider_agnostic_and_finite() -> None:
    scripted = ScriptedLLM((AgentResponse("grounded response"),))

    assert scripted.respond(AgentPrompt("inspect")).rendered_text == "grounded response"
    with pytest.raises(RuntimeError, match="budget exhausted"):
        scripted.respond(AgentPrompt("inspect again"))


def test_action_proposal_is_non_binding_evidence_only() -> None:
    proposal = _proposal()

    assert proposal.created_from_status is OfferStatus.VERIFIED_FEASIBLE
    assert not hasattr(proposal, "commit")
    assert not hasattr(proposal, "reserve")

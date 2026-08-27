from __future__ import annotations

import pytest

from src.verified_charging.network_offers.contracts import OfferStatus
from src.verified_charging.optimization.contracts import ChargingSlice, SessionAssignment
from src.verified_decision_agent.contracts import (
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
    NumericalField,
    OfferIdentity,
    ToolArgument,
    ToolCallProposal,
    VerifiedAllocation,
    VerifiedAllocationEvidence,
    WorkflowStage,
    build_grounded_message,
    create_action_proposal,
)
from src.verified_decision_agent.policy import ToolDefinition, ToolPolicy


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


def test_action_proposal_is_non_binding_evidence_only() -> None:
    proposal = _proposal()

    assert proposal.created_from_status is OfferStatus.VERIFIED_FEASIBLE
    assert not hasattr(proposal, "commit")
    assert not hasattr(proposal, "reserve")

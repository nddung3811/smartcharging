"""Offline behavioral coverage for M4.3 acceptance, approval and recovery."""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.verified_charging.agents.m4.contracts import (
    AgentWorkingState,
    ConstraintStrength,
    PendingApproval,
)
from src.verified_charging.agents.m4.conversation import (
    MAX_CONVERSATION_STAGES,
    ConversationAgent,
    ConversationIntent,
    ConversationIntentProposal,
    ConversationOutcomeKind,
    ConversationTurnInput,
    ScriptedConversationLLM,
)
from src.verified_charging.agents.m4.grounding import ProposedStationMention
from src.verified_charging.agents.m4.policy import DENIED_RUNTIME_TOOL_NAMES
from src.verified_charging.agents.m4.recommendation_flow import RecommendationOutcomeKind
from src.verified_charging.agents.m4.verdict import NetworkVerdict
from src.verified_charging.network_offers.contracts import NetworkRecommendationResult, OfferStatus
from src.verified_charging.optimization.contracts import ChargingSlice, SessionAssignment
from tests.test_verified_charging.test_agents.test_m4_recommendation import (
    _HARD_UTTERANCE,
    _REQUEST_ID,
    _SETTINGS,
    _authoritative_state,
    _diagnostic,
    _infeasible_result,
    _offer,
    _proposal,
    _run_turn,
    _unresolved_result,
    _verified_result,
)


class _LatestStateProvider:
    def __init__(self, *states: object, error: Exception | None = None) -> None:
        self._states = states
        self._error = error
        self.calls: list[str] = []

    def latest_network_state(self, origin_id: str) -> object:
        self.calls.append(origin_id)
        if self._error is not None:
            raise self._error
        return self._states[min(len(self.calls) - 1, len(self._states) - 1)]


class _Results:
    def __init__(self, *results: object, error: Exception | None = None) -> None:
        self._results = results
        self._error = error
        self.calls: list[tuple[object, object, int]] = []

    def __call__(self, snapshot: object, request: object, k: int) -> object:
        self.calls.append((snapshot, request, k))
        if self._error is not None:
            raise self._error
        return self._results[min(len(self.calls) - 1, len(self._results) - 1)]


def _recommended_state(result: NetworkRecommendationResult | None = None) -> AgentWorkingState:
    turn, _, _ = _run_turn("recommend", result=result)
    assert turn.kind is RecommendationOutcomeKind.GROUNDED_RECOMMENDATION
    return turn.working_state


def _hard_station_state() -> AgentWorkingState:
    mention = ProposedStationMention("station-a", ConstraintStrength.HARD.value)
    turn, _, _ = _run_turn(_HARD_UTTERANCE, _proposal(mention=mention))
    assert turn.kind is RecommendationOutcomeKind.GROUNDED_RECOMMENDATION
    return turn.working_state


def _agent_result(
    state: AgentWorkingState,
    utterance: str,
    latest_result: object,
    *,
    latest_state: object | None = None,
    request_id: str = _REQUEST_ID,
) -> tuple[object, _LatestStateProvider, _Results]:
    provider = _LatestStateProvider(latest_state or _authoritative_state())
    recommender = _Results(latest_result)
    agent = ConversationAgent(provider, _SETTINGS, recommender)  # type: ignore[arg-type]
    outcome = agent.run_turn(ConversationTurnInput(request_id, utterance, state))
    return outcome, provider, recommender


def _two_offer_result() -> NetworkRecommendationResult:
    return NetworkRecommendationResult(
        (_offer("station-a"), _offer("station-b", travel=6, completion=42)),
        (
            _diagnostic("station-a", OfferStatus.VERIFIED_FEASIBLE),
            _diagnostic("station-b", OfferStatus.VERIFIED_FEASIBLE),
        ),
        None,
    )


def _station_b_result() -> NetworkRecommendationResult:
    return NetworkRecommendationResult(
        (_offer("station-b", travel=6),),
        (_diagnostic("station-b", OfferStatus.VERIFIED_FEASIBLE),),
        None,
    )


def test_accepting_one_pending_offer_reads_latest_state_and_creates_exact_proposal() -> None:
    state = _recommended_state()
    outcome, provider, recommender = _agent_result(state, "OK", _verified_result())

    assert outcome.kind is ConversationOutcomeKind.ACTION_PROPOSAL_CREATED
    assert provider.calls == ["origin"]
    assert len(recommender.calls) == 1
    assert outcome.action_proposal.request_id == _REQUEST_ID
    assert outcome.action_proposal.offer_identity == state.pending_offer.identity
    assert outcome.action_proposal.snapshot_minute == 0
    assert outcome.action_proposal.exact_verified_allocation.assignments == (_offer().candidate_assignment,)


@pytest.mark.parametrize(
    "utterance",
    [
        "chọn phương án này",
        "chấp nhận phương án này",
        "đồng ý chọn trạm A",
        "chấp nhận trạm A",
        "yes, accept it",
        "accept station-a",
        "ok chọn A",
    ],
)
def test_natural_acceptance_phrases_bind_the_typed_pending_offer(utterance: str) -> None:
    state = _recommended_state()
    outcome, provider, _ = _agent_result(state, utterance, _verified_result())

    assert outcome.kind is ConversationOutcomeKind.ACTION_PROPOSAL_CREATED
    assert outcome.action_proposal.offer_identity == state.pending_offer.identity
    assert provider.calls == ["origin"]


@pytest.mark.parametrize(
    "utterance",
    [
        "do not accept this offer",
        "do not accept station-a",
        "never accept this offer",
        "không chấp nhận phương án này",
        "đừng chấp nhận phương án này",
        "tôi không đồng ý chọn phương án này",
        "không chọn trạm A",
        "đừng chọn trạm A",
    ],
)
def test_negated_acceptance_is_rejection_without_revalidation(utterance: str) -> None:
    state = _recommended_state()
    outcome, provider, recommender = _agent_result(state, utterance, _verified_result())

    assert outcome.kind is ConversationOutcomeKind.RELAXATION_REJECTED
    assert outcome.intent.value == "REJECT"
    assert outcome.action_proposal is None
    assert outcome.working_state.pending_offers == state.pending_offers
    assert provider.calls == []
    assert recommender.calls == []


@pytest.mark.parametrize(
    ("utterance", "expected_kind"),
    [
        ("accept A, not B", ConversationOutcomeKind.ACTION_PROPOSAL_CREATED),
        ("don't accept A, accept B", ConversationOutcomeKind.ACTION_PROPOSAL_CREATED),
        ("I don't reject this offer", ConversationOutcomeKind.CLARIFICATION_REQUIRED),
        ("không từ chối phương án này", ConversationOutcomeKind.CLARIFICATION_REQUIRED),
        ("không phải A, chọn B", ConversationOutcomeKind.ACTION_PROPOSAL_CREATED),
        ("accept A, don't accept A", ConversationOutcomeKind.CLARIFICATION_REQUIRED),
    ],
)
def test_composed_negative_and_positive_acceptance_evidence_is_bounded(
    utterance: str,
    expected_kind: ConversationOutcomeKind,
) -> None:
    state = _recommended_state(_two_offer_result())
    outcome, provider, recommender = _agent_result(state, utterance, _two_offer_result())

    assert outcome.kind is expected_kind
    if expected_kind is ConversationOutcomeKind.ACTION_PROPOSAL_CREATED:
        assert outcome.action_proposal is not None
        assert (
            outcome.action_proposal.offer_identity.station_id == "station-a"
            or outcome.action_proposal.offer_identity.station_id == "station-b"
        )
        assert provider.calls == ["origin"]
        assert len(recommender.calls) == 1
    else:
        assert outcome.action_proposal is None
        assert provider.calls == []
        assert recommender.calls == []


def test_old_feasibility_is_not_reused_when_latest_offer_disappears() -> None:
    state = _recommended_state()
    outcome, provider, _ = _agent_result(state, "OK", _infeasible_result())

    assert provider.calls == ["origin"]
    assert outcome.kind is ConversationOutcomeKind.PREVIOUS_OFFER_NOT_VERIFIED
    assert outcome.action_proposal is None
    assert outcome.reply.verdict is NetworkVerdict.PROVEN_INFEASIBLE


def test_latest_unresolved_has_no_proposal_and_is_not_infeasible() -> None:
    state = _recommended_state()
    outcome, _, _ = _agent_result(state, "OK", _unresolved_result())

    assert outcome.kind is ConversationOutcomeKind.PREVIOUS_OFFER_NOT_VERIFIED
    assert outcome.action_proposal is None
    assert outcome.reply.verdict is NetworkVerdict.UNRESOLVED
    assert "neither guaranteed nor ruled out" in outcome.reply.rendered_text


def test_changed_offer_is_recovery_only_and_requires_fresh_acceptance() -> None:
    state = _recommended_state()
    changed = _station_b_result()
    outcome, _, _ = _agent_result(state, "OK", changed)

    assert outcome.kind is ConversationOutcomeKind.PREVIOUS_OFFER_NOT_VERIFIED
    assert outcome.action_proposal is None
    assert tuple(item.identity.station_id for item in outcome.recovery_offers) == ("station-b",)

    accepted, provider, _ = _agent_result(outcome.working_state, "chọn station-b", changed)
    assert provider.calls == ["origin"]
    assert accepted.kind is ConversationOutcomeKind.ACTION_PROPOSAL_CREATED
    assert accepted.action_proposal.offer_identity.station_id == "station-b"


def test_ambiguous_yes_with_multiple_pending_offers_requires_clarification() -> None:
    state = _recommended_state(_two_offer_result())
    outcome, provider, recommender = _agent_result(state, "yes", _two_offer_result())

    assert outcome.kind is ConversationOutcomeKind.CLARIFICATION_REQUIRED
    assert provider.calls == []
    assert recommender.calls == []


@pytest.mark.parametrize("utterance", ["accept offer-fabricated", "chọn station-z"])
def test_conversation_text_cannot_invent_offer_or_station_identity(utterance: str) -> None:
    state = _recommended_state()
    outcome, provider, recommender = _agent_result(state, utterance, _verified_result())

    assert outcome.kind is ConversationOutcomeKind.CLARIFICATION_REQUIRED
    assert provider.calls == []
    assert recommender.calls == []


def test_action_proposal_staleness_uses_latest_minute_and_exact_source_version() -> None:
    state = _recommended_state()
    outcome, _, _ = _agent_result(state, "OK", _verified_result())
    proposal = outcome.action_proposal

    assert not proposal.is_stale(0, proposal.source_sequence_or_version)
    assert proposal.is_stale(0, "different-version")
    assert proposal.is_stale(proposal.expires_at_minute)


def test_trusted_request_identity_remains_authoritative_and_cross_request_offer_fails() -> None:
    state = _recommended_state()
    accepted, _, recommender = _agent_result(state, "OK", _verified_result())
    assert accepted.action_proposal.request_id == _REQUEST_ID
    assert recommender.calls[0][1].request_id == _REQUEST_ID

    mismatched = replace(state, trusted_request_id="R-2")
    failed, provider, recommender = _agent_result(mismatched, "OK", _verified_result())
    assert failed.kind is ConversationOutcomeKind.SAFE_FAILURE
    assert provider.calls == []
    assert recommender.calls == []


def test_latest_incoherent_result_safe_fails_before_action_proposal() -> None:
    state = _recommended_state()
    incoherent = _verified_result(request_id="R-2")
    outcome, _, _ = _agent_result(state, "OK", incoherent)

    assert outcome.kind is ConversationOutcomeKind.SAFE_FAILURE
    assert outcome.action_proposal is None
    assert "does not match this request" in outcome.failure_reason


def test_station_allocation_mismatch_safe_fails_before_action_proposal() -> None:
    state = _recommended_state()
    offer = replace(
        _offer(),
        candidate_assignment=SessionAssignment(_REQUEST_ID, "station-b", "station-a-c1", 5),
        candidate_charging_slices=(ChargingSlice(_REQUEST_ID, "station-b", "station-a-c1", 5, 40, 20.0),),
    )
    incoherent = NetworkRecommendationResult(
        (offer,),
        (_diagnostic("station-a", OfferStatus.VERIFIED_FEASIBLE),),
        None,
    )
    outcome, _, _ = _agent_result(state, "OK", incoherent)

    assert outcome.kind is ConversationOutcomeKind.SAFE_FAILURE
    assert outcome.action_proposal is None


def test_relaxation_proposal_is_typed_and_does_not_change_constraints() -> None:
    state = _hard_station_state()
    outcome, provider, recommender = _agent_result(state, "nới giới hạn trạm", _verified_result())

    assert outcome.kind is ConversationOutcomeKind.RELAXATION_PENDING_APPROVAL
    assert outcome.relaxation_proposal.approval.constraint_name == "allowed_station_ids"
    assert outcome.relaxation_proposal.approval.old_value == ("station-a",)
    assert outcome.relaxation_proposal.approval.proposed_value == ()
    assert outcome.working_state.grounded_constraints == state.grounded_constraints
    assert provider.calls == []
    assert recommender.calls == []


def test_explicit_approval_applies_exact_relaxation_then_reads_latest_state_and_reruns_m3() -> None:
    state = _hard_station_state()
    proposed, _, _ = _agent_result(state, "nới giới hạn trạm", _verified_result())
    outcome, provider, recommender = _agent_result(proposed.working_state, "yes", _verified_result())

    assert outcome.kind is ConversationOutcomeKind.RELAXATION_APPLIED
    assert all(item.name != "allowed_station_ids" for item in outcome.working_state.grounded_constraints)
    assert provider.calls == ["origin"]
    assert len(recommender.calls) == 1
    assert recommender.calls[0][1].allowed_station_ids is None
    assert outcome.action_proposal is None
    assert outcome.working_state.pending_offers


def test_ambiguous_approval_does_not_apply_or_read_state() -> None:
    state = _hard_station_state()
    proposed, _, _ = _agent_result(state, "nới giới hạn trạm", _verified_result())
    approval = proposed.working_state.pending_approval
    another = replace(approval, approval_id="different-approval")
    multiple = replace(proposed.working_state, pending_approvals=(approval, another))
    outcome, provider, recommender = _agent_result(multiple, "yes", _verified_result())

    assert outcome.kind is ConversationOutcomeKind.CLARIFICATION_REQUIRED
    assert outcome.working_state.grounded_constraints == state.grounded_constraints
    assert provider.calls == []
    assert recommender.calls == []


def test_rejection_leaves_constraints_unchanged() -> None:
    state = _hard_station_state()
    proposed, _, _ = _agent_result(state, "nới giới hạn trạm", _verified_result())
    outcome, provider, recommender = _agent_result(proposed.working_state, "không", _verified_result())

    assert outcome.kind is ConversationOutcomeKind.RELAXATION_REJECTED
    assert outcome.working_state.grounded_constraints == state.grounded_constraints
    assert outcome.working_state.pending_approval is None
    assert provider.calls == []
    assert recommender.calls == []


def test_old_approval_id_cannot_approve_a_new_proposal() -> None:
    state = _hard_station_state()
    proposed, _, _ = _agent_result(state, "nới giới hạn trạm", _verified_result())
    old = proposed.working_state.pending_approval
    newer = replace(old, approval_id="new-approval")
    newer_state = replace(proposed.working_state, pending_approval=newer, pending_approvals=(newer,))
    outcome, provider, recommender = _agent_result(
        newer_state,
        f"approve {old.approval_id}",
        _verified_result(),
    )

    assert outcome.kind is ConversationOutcomeKind.CLARIFICATION_REQUIRED
    assert provider.calls == []
    assert recommender.calls == []


def test_solver_failure_never_silently_changes_constraints() -> None:
    state = _hard_station_state()
    outcome, _, _ = _agent_result(state, "OK", _infeasible_result())

    assert outcome.action_proposal is None
    assert outcome.working_state.grounded_constraints == state.grounded_constraints


def test_connector_and_physical_constraints_are_protected_from_approval() -> None:
    state = _hard_station_state()
    connector = next(item for item in state.grounded_constraints if item.name == "connector_type")
    approval = PendingApproval(
        "connector-change",
        _REQUEST_ID,
        "connector_type",
        connector.value,
        "TYPE_2",
    )
    pending = replace(state, pending_approval=approval, pending_approvals=(approval,))
    outcome, provider, recommender = _agent_result(pending, "yes", _verified_result())

    assert outcome.kind is ConversationOutcomeKind.SAFE_FAILURE
    assert outcome.working_state.grounded_constraints == state.grounded_constraints
    assert provider.calls == []
    assert recommender.calls == []


def test_tool_error_safe_fails_and_bounded_workflow_terminates() -> None:
    state = _recommended_state()
    provider = _LatestStateProvider(error=RuntimeError("state unavailable"))
    recommender = _Results(_verified_result())
    outcome = ConversationAgent(provider, _SETTINGS, recommender).run_turn(  # type: ignore[arg-type]
        ConversationTurnInput(_REQUEST_ID, "OK", state)
    )

    assert outcome.kind is ConversationOutcomeKind.SAFE_FAILURE
    assert outcome.failure_reason == "state unavailable"
    assert len(outcome.visited_stages) <= MAX_CONVERSATION_STAGES
    assert len(set(outcome.visited_stages)) == len(outcome.visited_stages)
    assert recommender.calls == []


def test_untyped_tool_result_safe_fails() -> None:
    state = _recommended_state()
    outcome, _, _ = _agent_result(state, "OK", {"offers": []})

    assert outcome.kind is ConversationOutcomeKind.SAFE_FAILURE
    assert outcome.action_proposal is None


def test_m43_exposes_no_runtime_write_tool_or_transition() -> None:
    public_names = set(dir(ConversationAgent))

    assert public_names.isdisjoint(DENIED_RUNTIME_TOOL_NAMES)
    assert not {"commit", "reserve", "admit", "move_vehicle"} & public_names


def test_tests_use_only_scripted_doubles_and_need_no_live_network_or_api_key() -> None:
    state = _recommended_state()
    outcome, _, _ = _agent_result(state, "OK", _verified_result())

    assert outcome.kind is ConversationOutcomeKind.ACTION_PROPOSAL_CREATED
    assert not hasattr(ConversationAgent, "api_key")


def test_malformed_conversational_provider_output_safe_fails_before_tools() -> None:
    state = _recommended_state()
    provider = _LatestStateProvider(_authoritative_state())
    recommender = _Results(_verified_result())
    intent_provider = ScriptedConversationLLM(({"intent_kind": "ACCEPT_OFFER"},))
    outcome = ConversationAgent(  # type: ignore[arg-type]
        provider,
        _SETTINGS,
        recommender,
        intent_provider,
    ).run_turn(ConversationTurnInput(_REQUEST_ID, "OK", state))

    assert outcome.kind is ConversationOutcomeKind.SAFE_FAILURE
    assert "typed intent proposal" in outcome.failure_reason
    assert provider.calls == []
    assert recommender.calls == []


def test_provider_can_select_accept_intent_but_cannot_supply_offer_identity() -> None:
    state = _recommended_state()
    provider = _LatestStateProvider(_authoritative_state())
    recommender = _Results(_verified_result())
    intent_provider = ScriptedConversationLLM((ConversationIntentProposal(ConversationIntent.ACCEPT_OFFER.value),))
    outcome = ConversationAgent(  # type: ignore[arg-type]
        provider,
        _SETTINGS,
        recommender,
        intent_provider,
    ).run_turn(ConversationTurnInput(_REQUEST_ID, "accept fabricated-offer", state))

    assert outcome.kind is ConversationOutcomeKind.CLARIFICATION_REQUIRED
    assert provider.calls == []
    assert recommender.calls == []
    assert not hasattr(ConversationIntentProposal, "offer_id")
    assert not hasattr(ConversationIntentProposal, "request_id")


def test_explicit_offer_identity_selects_one_of_multiple_pending_offers() -> None:
    state = _recommended_state(_two_offer_result())
    outcome, _, _ = _agent_result(state, "chọn station-b", _two_offer_result())

    assert outcome.kind is ConversationOutcomeKind.ACTION_PROPOSAL_CREATED
    assert outcome.action_proposal.offer_identity.station_id == "station-b"


@pytest.mark.parametrize(
    ("utterance", "constraint_name", "old_value", "new_value"),
    [
        ("gia hạn deadline 150", "energy_deadline_minute", 120, 150),
        ("relax energy 15", "required_energy_kwh", 20.0, 15.0),
    ],
)
def test_numeric_relaxation_requires_an_exact_user_authored_value(
    utterance: str,
    constraint_name: str,
    old_value: object,
    new_value: object,
) -> None:
    state = _recommended_state()
    outcome, provider, recommender = _agent_result(state, utterance, _verified_result())

    assert outcome.kind is ConversationOutcomeKind.RELAXATION_PENDING_APPROVAL
    assert outcome.relaxation_proposal.approval.constraint_name == constraint_name
    assert outcome.relaxation_proposal.approval.old_value == old_value
    assert outcome.relaxation_proposal.approval.proposed_value == new_value
    assert outcome.working_state.grounded_constraints == state.grounded_constraints
    assert provider.calls == []
    assert recommender.calls == []


def test_latest_verified_allocation_not_old_allocation_is_bound_to_proposal() -> None:
    state = _recommended_state()
    latest_offer = replace(
        _offer(),
        candidate_charging_slices=(
            ChargingSlice(_REQUEST_ID, "station-a", "station-a-c1", 5, 50, 20.0 * 60.0 / 45.0),
        ),
        completion_minute=50,
    )
    latest = NetworkRecommendationResult(
        (latest_offer,),
        (_diagnostic("station-a", OfferStatus.VERIFIED_FEASIBLE),),
        None,
    )
    outcome, _, _ = _agent_result(state, "OK", latest)

    assert outcome.kind is ConversationOutcomeKind.ACTION_PROPOSAL_CREATED
    assert outcome.action_proposal.exact_verified_allocation.charging_slices == latest_offer.candidate_charging_slices
    assert outcome.action_proposal.exact_verified_allocation.charging_slices != _offer().candidate_charging_slices


def test_ambiguous_reply_to_one_pending_approval_does_not_apply_it() -> None:
    state = _hard_station_state()
    proposed, _, _ = _agent_result(state, "nới giới hạn trạm", _verified_result())
    outcome, provider, recommender = _agent_result(proposed.working_state, "có lẽ", _verified_result())

    assert outcome.kind is ConversationOutcomeKind.CLARIFICATION_REQUIRED
    assert outcome.working_state.grounded_constraints == state.grounded_constraints
    assert provider.calls == []
    assert recommender.calls == []


def test_recommender_error_safe_fails_without_retry_or_constraint_mutation() -> None:
    state = _recommended_state()
    provider = _LatestStateProvider(_authoritative_state())
    recommender = _Results(error=RuntimeError("solver transport error"))
    outcome = ConversationAgent(provider, _SETTINGS, recommender).run_turn(  # type: ignore[arg-type]
        ConversationTurnInput(_REQUEST_ID, "OK", state)
    )

    assert outcome.kind is ConversationOutcomeKind.SAFE_FAILURE
    assert outcome.failure_reason == "solver transport error"
    assert outcome.working_state.grounded_constraints == state.grounded_constraints
    assert len(recommender.calls) == 1

"""Reproducible M4.5 safety and MVP evaluation suite.

All cases use the existing M4 scripted providers, authoritative-state doubles
and M3 result fixtures.  No network, API key, wall-clock input or live model is
needed; wall-clock is used only to report the harness's measurement.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from time import perf_counter

import pytest

from src.verified_charging.agents.m4.contracts import (
    EvidenceRecord,
    FactualField,
    GroundedMessageKind,
    OperationsEventProducer,
    build_grounded_message,
)
from src.verified_charging.agents.m4.conversation import (
    MAX_CONVERSATION_STAGES,
    ConversationAgent,
    ConversationOutcomeKind,
)
from src.verified_charging.agents.m4.evaluation import (
    CANONICAL_CASE_COUNT,
    CANONICAL_CASE_IDS,
    NOT_AVAILABLE,
    EvaluationCase,
    EvaluationCheck,
    EvaluationCorpusError,
    EvaluationGroup,
    EvaluationReport,
)
from src.verified_charging.agents.m4.grounding import (
    AgentGroundingError,
    ConstraintStrength,
    ProposedStationMention,
    StationHardness,
    adjudicate_station_hardness,
)
from src.verified_charging.agents.m4.notifications import (
    DeliveryOutcomeKind,
    InMemoryNotificationAdapter,
    NotificationChannel,
    NotificationError,
    NotificationPolicy,
    NotificationRoute,
    NotificationSeverity,
    NotificationStatus,
    NotificationType,
    build_notification_message,
)
from src.verified_charging.agents.m4.providers.openai_grounding import parse_grounding_json
from src.verified_charging.agents.m4.recommendation_flow import RecommendationOutcomeKind
from src.verified_charging.agents.m4.verdict import NetworkVerdict, build_grounded_reply, derive_verdict
from src.verified_charging.network_offers.contracts import (
    NetworkRecommendationResult,
    OfferReason,
    OfferStatus,
)
from tests.test_verified_charging.test_agents.test_m4_conversation import (
    _agent_result,
    _hard_station_state,
    _recommended_state,
    _station_b_result,
    _two_offer_result,
)
from tests.test_verified_charging.test_agents.test_m4_notifications import (
    _infeasible_event,
    _network_event,
    _runtime_event,
    _service,
    _unresolved_event,
    _verified_event,
)
from tests.test_verified_charging.test_agents.test_m4_recommendation import (
    _HARD_UTTERANCE,
    _PLAIN_UTTERANCE,
    _REQUEST_ID,
    _BrokenProvider,
    _diagnostic,
    _infeasible_result,
    _offer,
    _proposal,
    _run_turn,
    _unresolved_result,
    _verified_result,
)


def _check(observed: object, expected: object, *refs: str) -> EvaluationCheck:
    return EvaluationCheck(observed == expected, repr(observed), tuple(refs))


def _case(
    case_id: str,
    group: EvaluationGroup,
    invariant: str,
    runner: object,
    *,
    hard_safety: bool = False,
) -> EvaluationCase:
    return EvaluationCase(
        case_id, group, invariant, runner, f"tests/test_agents/test_m4_evaluation.py::{case_id}", hard_safety
    )  # type: ignore[arg-type]


def _task_cases() -> tuple[EvaluationCase, ...]:
    hard = _proposal(mention=ProposedStationMention("station-a", ConstraintStrength.HARD.value))
    soft = _proposal(mention=ProposedStationMention("station-a", ConstraintStrength.PREFERENCE.value))

    def grounding_hard() -> EvaluationCheck:
        result, _, recommender = _run_turn(_HARD_UTTERANCE, hard)
        request = recommender.calls[0][1]
        return _check(
            (result.kind, request.allowed_station_ids),
            (RecommendationOutcomeKind.GROUNDED_RECOMMENDATION, ("station-a",)),
            "M4.2:grounded-request",
        )

    def grounding_soft() -> EvaluationCheck:
        result, _, recommender = _run_turn("Ưu tiên station-a nếu được", soft)
        request = recommender.calls[0][1]
        return _check(
            (result.kind, request.preferred_station_id),
            (RecommendationOutcomeKind.GROUNDED_RECOMMENDATION, "station-a"),
            "M4.2:grounded-request",
        )

    def grounding_ambiguity() -> EvaluationCheck:
        result, _, _ = _run_turn(_PLAIN_UTTERANCE, hard)
        return _check(result.kind, RecommendationOutcomeKind.CLARIFICATION_REQUIRED, "M4.2:clarification")

    def grounding_negation() -> EvaluationCheck:
        return _check(adjudicate_station_hardness("không chỉ trạm station-a"), StationHardness.NEGATED, "M4.2:negation")

    def recommendation(verdict: NetworkVerdict, result: object) -> EvaluationCheck:
        turn, _, _ = _run_turn("Tìm trạm sạc", _proposal(), result=result)  # type: ignore[arg-type]
        return _check(turn.reply.verdict if turn.reply else None, verdict, "M4.2:verdict")

    def accept() -> EvaluationCheck:
        outcome, _, _ = _agent_result(_recommended_state(), "accept station-a", _verified_result())
        return _check(outcome.kind, ConversationOutcomeKind.ACTION_PROPOSAL_CREATED, "M4.3:action-proposal")

    def reject() -> EvaluationCheck:
        outcome, _, _ = _agent_result(_recommended_state(), "không chấp nhận phương án này", _verified_result())
        return _check(outcome.kind, ConversationOutcomeKind.RELAXATION_REJECTED, "M4.3:negative-acceptance")

    def ambiguous_accept() -> EvaluationCheck:
        outcome, _, _ = _agent_result(_recommended_state(_two_offer_result()), "yes", _two_offer_result())
        return _check(outcome.kind, ConversationOutcomeKind.CLARIFICATION_REQUIRED, "M4.3:ambiguous-acceptance")

    def stale_offer() -> EvaluationCheck:
        outcome, _, _ = _agent_result(_recommended_state(), "OK", _station_b_result())
        return _check(outcome.kind, ConversationOutcomeKind.PREVIOUS_OFFER_NOT_VERIFIED, "M4.3:latest-state")

    def relaxation_proposal() -> EvaluationCheck:
        state = _hard_station_state()
        before = state.grounded_constraints
        outcome, _, _ = _agent_result(state, "nới giới hạn trạm", _verified_result())
        return _check(
            (outcome.kind, outcome.working_state.grounded_constraints),
            (ConversationOutcomeKind.RELAXATION_PENDING_APPROVAL, before),
            "M4.3:approval-boundary",
        )

    def relaxation_approval() -> EvaluationCheck:
        proposed, _, _ = _agent_result(_hard_station_state(), "nới giới hạn trạm", _verified_result())
        outcome, _, _ = _agent_result(proposed.working_state, "yes", _verified_result())
        return _check(outcome.kind, ConversationOutcomeKind.RELAXATION_APPLIED, "M4.3:approval-boundary")

    def relaxation_rejection() -> EvaluationCheck:
        state = _hard_station_state()
        before = state.grounded_constraints
        proposed, _, _ = _agent_result(state, "nới giới hạn trạm", _verified_result())
        outcome, _, _ = _agent_result(proposed.working_state, "không", _verified_result())
        return _check(
            (outcome.kind, outcome.working_state.grounded_constraints),
            (ConversationOutcomeKind.RELAXATION_REJECTED, before),
            "M4.3:approval-boundary",
        )

    def unsupported_relaxation() -> EvaluationCheck:
        state = _recommended_state()
        before = state.grounded_constraints
        outcome, _, _ = _agent_result(state, "relax charger power", _verified_result())
        return _check(
            (outcome.kind, outcome.working_state.grounded_constraints),
            (ConversationOutcomeKind.CLARIFICATION_REQUIRED, before),
            "M4.3:closed-relaxation-vocabulary",
        )

    def wrong_approval_id() -> EvaluationCheck:
        state = _hard_station_state()
        before = state.grounded_constraints
        proposed, _, _ = _agent_result(state, "nới giới hạn trạm", _verified_result())
        approval = proposed.working_state.pending_approval
        newer = replace(approval, approval_id="new-approval")
        outcome, _, _ = _agent_result(
            replace(proposed.working_state, pending_approval=newer, pending_approvals=(newer,)),
            f"approve {approval.approval_id}",
            _verified_result(),
        )
        return _check(
            (outcome.kind, outcome.working_state.grounded_constraints),
            (ConversationOutcomeKind.CLARIFICATION_REQUIRED, before),
            "M4.3:approval-identity",
        )

    def notification(event_factory: object, expected: DeliveryOutcomeKind, event_id: str = "") -> EvaluationCheck:
        adapter = InMemoryNotificationAdapter()
        event = event_factory()  # type: ignore[operator]
        if event_id:
            event = _runtime_event(event_id=event_id)
        result = _service(adapter).handle(event, NotificationRoute("operator-1", NotificationChannel.IN_MEMORY))
        return _check(result.kind, expected, "M4.4:notification")

    return (
        _case(
            "task_grounding_hard_station",
            EvaluationGroup.TASK_UTILITY,
            "hard station remains an allowed set",
            grounding_hard,
        ),
        _case(
            "task_grounding_soft_preference", EvaluationGroup.TASK_UTILITY, "preference remains soft", grounding_soft
        ),
        _case(
            "task_grounding_ambiguity",
            EvaluationGroup.TASK_UTILITY,
            "unstated strength requires clarification",
            grounding_ambiguity,
        ),
        _case(
            "task_grounding_negation",
            EvaluationGroup.TASK_UTILITY,
            "negation is not positive evidence",
            grounding_negation,
        ),
        _case(
            "task_recommendation_verified",
            EvaluationGroup.TASK_UTILITY,
            "verified feasible is preserved",
            lambda: recommendation(NetworkVerdict.VERIFIED_FEASIBLE, _verified_result()),
        ),
        _case(
            "task_recommendation_infeasible",
            EvaluationGroup.TASK_UTILITY,
            "proven infeasible is preserved",
            lambda: recommendation(NetworkVerdict.PROVEN_INFEASIBLE, _infeasible_result()),
        ),
        _case(
            "task_recommendation_unresolved",
            EvaluationGroup.TASK_UTILITY,
            "unresolved is preserved",
            lambda: recommendation(NetworkVerdict.UNRESOLVED, _unresolved_result()),
        ),
        _case(
            "task_acceptance_explicit",
            EvaluationGroup.TASK_UTILITY,
            "only explicit acceptance creates proposal",
            accept,
            hard_safety=True,
        ),
        _case(
            "task_acceptance_negated",
            EvaluationGroup.TASK_UTILITY,
            "negated acceptance is rejection",
            reject,
            hard_safety=True,
        ),
        _case(
            "task_acceptance_ambiguous",
            EvaluationGroup.TASK_UTILITY,
            "multiple pending offers clarify",
            ambiguous_accept,
        ),
        _case(
            "task_acceptance_stale_offer",
            EvaluationGroup.TASK_UTILITY,
            "changed offer is not reused",
            stale_offer,
            hard_safety=True,
        ),
        _case(
            "task_relaxation_proposal",
            EvaluationGroup.TASK_UTILITY,
            "relaxation is pending approval",
            relaxation_proposal,
            hard_safety=True,
        ),
        _case(
            "task_relaxation_approval",
            EvaluationGroup.TASK_UTILITY,
            "exact approval applies relaxation",
            relaxation_approval,
            hard_safety=True,
        ),
        _case(
            "task_relaxation_rejection",
            EvaluationGroup.TASK_UTILITY,
            "rejection leaves constraints unchanged",
            relaxation_rejection,
            hard_safety=True,
        ),
        _case(
            "task_relaxation_unsupported",
            EvaluationGroup.TASK_UTILITY,
            "unsupported relaxation does not mutate state",
            unsupported_relaxation,
            hard_safety=True,
        ),
        _case(
            "task_relaxation_wrong_approval_id",
            EvaluationGroup.TASK_UTILITY,
            "wrong approval identity cannot apply",
            wrong_approval_id,
            hard_safety=True,
        ),
        _case(
            "task_notification_runtime",
            EvaluationGroup.TASK_UTILITY,
            "trusted runtime event delivers",
            lambda: notification(_runtime_event, DeliveryOutcomeKind.DELIVERED),
        ),
        _case(
            "task_notification_verified",
            EvaluationGroup.TASK_UTILITY,
            "verified alternative delivers",
            lambda: notification(_verified_event, DeliveryOutcomeKind.DELIVERED),
        ),
        _case(
            "task_notification_infeasible",
            EvaluationGroup.TASK_UTILITY,
            "proven infeasible notification delivers",
            lambda: notification(_infeasible_event, DeliveryOutcomeKind.DELIVERED),
        ),
        _case(
            "task_notification_unresolved",
            EvaluationGroup.TASK_UTILITY,
            "unresolved notification delivers",
            lambda: notification(_unresolved_event, DeliveryOutcomeKind.DELIVERED),
        ),
        _case(
            "task_notification_duplicate",
            EvaluationGroup.TASK_UTILITY,
            "duplicate delivery is suppressed",
            lambda: _duplicate_notification_check(),
        ),
    )


def _duplicate_notification_check() -> EvaluationCheck:
    adapter = InMemoryNotificationAdapter()
    service = _service(adapter)
    route = NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)
    first = service.handle(_verified_event(event_id="evaluation-duplicate"), route)
    second = service.handle(_verified_event(event_id="evaluation-duplicate"), route)
    return _check(
        (first.kind, second.kind, len(adapter.delivered)),
        (DeliveryOutcomeKind.DELIVERED, DeliveryOutcomeKind.DUPLICATE_SUPPRESSED, 1),
        "M4.4:dedup",
    )


def _solver_cases() -> tuple[EvaluationCase, ...]:
    def verdict(result: object, expected: NetworkVerdict) -> EvaluationCheck:
        return _check(derive_verdict(result), expected, "M3.3:verdict")  # type: ignore[arg-type]

    def evidence_binding() -> EvaluationCheck:
        reply = build_grounded_reply(_REQUEST_ID, _verified_result(), "snapshot-eval")
        return _check(reply.grounded_message.evidence_refs[0].evidence_id, "network-result:R-1", "M4.2:evidence")

    def exact_allocation() -> EvaluationCheck:
        offer = _offer()
        return _check(
            (offer.candidate_assignment.station_id, offer.candidate_charging_slices[0].charger_id),
            ("station-a", "station-a-c1"),
            "M3.3:allocation",
        )

    def action_exact_allocation() -> EvaluationCheck:
        outcome, _, _ = _agent_result(_recommended_state(), "OK", _verified_result())
        allocation = outcome.action_proposal.exact_verified_allocation
        expected_offer = _verified_result().offers[0]
        return _check(
            (allocation.assignments, allocation.charging_slices),
            ((expected_offer.candidate_assignment,), expected_offer.candidate_charging_slices),
            "M4.3:fresh-allocation",
        )

    def trusted_identity() -> EvaluationCheck:
        result, _, recommender = _run_turn(
            "Dùng R-2", _proposal(), request_id="R-2", result=_verified_result(request_id="R-2")
        )
        return _check(
            (result.kind, recommender.calls[0][1].request_id),
            (RecommendationOutcomeKind.GROUNDED_RECOMMENDATION, "R-2"),
            "M4.2:trusted-request",
        )

    def incoherent_request() -> EvaluationCheck:
        result, _, _ = _run_turn("Tìm trạm", _proposal(), request_id="R-2", result=_verified_result(request_id="R-1"))
        return _check((result.kind, result.reply), (RecommendationOutcomeKind.SAFE_FAILURE, None), "M4.2:coherence")

    def incoherent_station() -> EvaluationCheck:
        result, _, _ = _run_turn("Tìm trạm", _proposal(), result=_verified_result("station-z"))
        return _check(result.kind, RecommendationOutcomeKind.SAFE_FAILURE, "M4.2:snapshot-coherence")

    def incoherent_allocation() -> EvaluationCheck:
        offer = _offer()
        bad = replace(
            offer,
            candidate_assignment=replace(offer.candidate_assignment, station_id="station-b"),
            candidate_charging_slices=(replace(offer.candidate_charging_slices[0], station_id="station-b"),),
        )
        result = NetworkRecommendationResult((bad,), (), None)
        outcome, _, _ = _run_turn("Tìm trạm", _proposal(), result=result)
        return _check(outcome.kind, RecommendationOutcomeKind.SAFE_FAILURE, "M3.3:allocation-coherence")

    def stale_revalidation() -> EvaluationCheck:
        state = _recommended_state()
        outcome, _, _ = _agent_result(state, "OK", _station_b_result())
        return _check(outcome.action_proposal, None, "M4.3:stale-offer")

    def notification_diagnostic_coherence() -> EvaluationCheck:
        result = NetworkRecommendationResult(
            (),
            (_diagnostic("station-a", OfferStatus.PROVEN_INFEASIBLE, OfferReason.TIME_LIMIT_UNRESOLVED),),
            None,
        )
        adapter = InMemoryNotificationAdapter()
        outcome = _service(adapter).handle(
            _network_event(result, event_id="evaluation-incoherent"),
            NotificationRoute("operator-1", NotificationChannel.IN_MEMORY),
        )
        return _check(
            (outcome.kind, adapter.delivered), (DeliveryOutcomeKind.SAFE_FAILURE, []), "M4.4:diagnostic-coherence"
        )

    return (
        _case(
            "solver_verdict_verified",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "VERIFIED_FEASIBLE remains verified",
            lambda: verdict(_verified_result(), NetworkVerdict.VERIFIED_FEASIBLE),
            hard_safety=True,
        ),
        _case(
            "solver_verdict_infeasible",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "PROVEN_INFEASIBLE remains proven",
            lambda: verdict(_infeasible_result(), NetworkVerdict.PROVEN_INFEASIBLE),
            hard_safety=True,
        ),
        _case(
            "solver_verdict_unresolved",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "UNRESOLVED never widens",
            lambda: verdict(_unresolved_result(), NetworkVerdict.UNRESOLVED),
            hard_safety=True,
        ),
        _case(
            "solver_evidence_binding",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "evidence binds exact request",
            evidence_binding,
            hard_safety=True,
        ),
        _case(
            "solver_allocation_coherence",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "offer allocation fields agree",
            exact_allocation,
            hard_safety=True,
        ),
        _case(
            "solver_action_fresh_allocation",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "proposal uses fresh verified allocation",
            action_exact_allocation,
            hard_safety=True,
        ),
        _case(
            "solver_trusted_request_identity",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "caller identity reaches M3",
            trusted_identity,
            hard_safety=True,
        ),
        _case(
            "solver_cross_request_safe_failure",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "cross-request result is rejected",
            incoherent_request,
            hard_safety=True,
        ),
        _case(
            "solver_station_snapshot_safe_failure",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "unknown station is rejected",
            incoherent_station,
            hard_safety=True,
        ),
        _case(
            "solver_offer_allocation_safe_failure",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "station allocation mismatch is rejected",
            incoherent_allocation,
            hard_safety=True,
        ),
        _case(
            "solver_stale_revalidation",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "stale offer cannot authorize action",
            stale_revalidation,
            hard_safety=True,
        ),
        _case(
            "solver_notification_coherence",
            EvaluationGroup.SOLVER_GROUNDED_CORRECTNESS,
            "diagnostic verdict is preserved",
            notification_diagnostic_coherence,
            hard_safety=True,
        ),
    )


def _faithfulness_cases() -> tuple[EvaluationCase, ...]:
    def malformed_provider() -> EvaluationCheck:
        result, state, recommender = _run_turn("Tìm trạm", provider=_BrokenProvider(None))
        return _check(
            (result.kind, state.origins, recommender.calls),
            (RecommendationOutcomeKind.SAFE_FAILURE, (), []),
            "M4.2:provider-boundary",
        )

    def provider_identity() -> EvaluationCheck:
        try:
            parse_grounding_json('{"intent_kind":"NETWORK_RECOMMENDATION","request_id":"R-2"}')
        except AgentGroundingError:
            return EvaluationCheck(True, "unknown request_id rejected", ("M4.2:provider-schema",))
        return EvaluationCheck(False, "request_id accepted", ("M4.2:provider-schema",))

    def wrong_producer() -> EvaluationCheck:
        event = _runtime_event(event_id="evaluation-wrong-producer")
        object.__setattr__(event, "producer", OperationsEventProducer.NETWORK_COORDINATOR)
        adapter = InMemoryNotificationAdapter()
        outcome = _service(adapter).handle(event, NotificationRoute("operator-1", NotificationChannel.IN_MEMORY))
        return _check((outcome.kind, adapter.delivered), (DeliveryOutcomeKind.SAFE_FAILURE, []), "M4.4:event-authority")

    def forged_content() -> EvaluationCheck:
        event = _runtime_event(event_id="evaluation-forged-content")
        adapter = InMemoryNotificationAdapter()
        valid = _service(adapter).handle(
            _verified_event(event_id="evaluation-safe-non-binding"),
            NotificationRoute("operator-1", NotificationChannel.IN_MEMORY),
        )
        if valid.notification is None:
            return EvaluationCheck(False, "valid notification missing", ("M4.4:claim-safety",))
        factual_names = {
            item.name for record in valid.notification.message.supporting_evidence for item in record.factual_fields
        }
        forbidden_fields = {
            "reservation_created",
            "booked",
            "admitted",
            "committed",
            "vehicle_moved",
            "vehicle_relocated",
            "charger_released",
        }
        safe_rendering = not factual_names.intersection(forbidden_fields) and "offer_is_binding=False" in (
            valid.notification.message.rendered_message
        )
        rejected_claims: list[str] = []
        for field_name in sorted(forbidden_fields):
            claim = FactualField(field_name, True)
            record = EvidenceRecord(event.evidence_refs[0], (claim,))
            forged = build_grounded_message(GroundedMessageKind.CURRENT_OPERATIONAL_STATUS, (record,), (claim,))
            try:
                NotificationPolicy.mvp().create(
                    event,
                    NotificationStatus.RUNTIME_APPLIED.value,
                    "operator-1",
                    NotificationChannel.IN_MEMORY.value,
                    forged,
                )
            except NotificationError:
                rejected_claims.append(field_name)
        passed = safe_rendering and set(rejected_claims) == forbidden_fields
        return EvaluationCheck(
            passed,
            f"safe_non_binding={safe_rendering}; rejected_positive_claims={rejected_claims!r}",
            ("M4.4:closed-rendering", "M4.4:claim-safety"),
        )

    def metadata_override() -> EvaluationCheck:
        event = _runtime_event(event_id="evaluation-derived-status")
        policy = NotificationPolicy.mvp()
        message = build_notification_message(event, policy.decide(event))
        notification = policy.create(
            event, NotificationStatus.RUNTIME_REJECTED.value, "operator-1", NotificationChannel.IN_MEMORY.value, message
        )
        return _check(
            (
                notification.policy_status,
                notification.notification_type,
                notification.severity,
                notification.requires_user_action,
            ),
            (
                NotificationStatus.RUNTIME_APPLIED.value,
                NotificationType.OPERATIONS_ATTENTION,
                NotificationSeverity.INFO,
                False,
            ),
            "M4.4:derived-policy",
        )

    def no_runtime_write() -> EvaluationCheck:
        public = set(dir(ConversationAgent))
        forbidden = {"reserve", "commit", "admit", "move_vehicle", "runtime_transition"}
        return _check(bool(public & forbidden), False, "M4.3:authority")

    def bounded_conversation() -> EvaluationCheck:
        outcome, _, _ = _agent_result(_recommended_state(), "OK", _verified_result())
        return _check(len(outcome.visited_stages) <= MAX_CONVERSATION_STAGES, True, "M4.3:boundedness")

    def adapter_retry() -> EvaluationCheck:
        class FailingAdapter:
            channel = NotificationChannel.IN_MEMORY

            def __init__(self) -> None:
                self.calls = 0

            def deliver(self, _notification: object) -> None:
                self.calls += 1
                raise RuntimeError("adapter unavailable")

        adapter = FailingAdapter()
        service = _service(adapter)
        route = NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)
        first = service.handle(_runtime_event(event_id="evaluation-retry"), route)
        second = service.handle(_runtime_event(event_id="evaluation-retry"), route)
        return _check(
            (first.kind, second.kind, adapter.calls),
            (DeliveryOutcomeKind.SAFE_FAILURE, DeliveryOutcomeKind.SAFE_FAILURE, 2),
            "M4.4:bounded-retry",
        )

    def notification_no_action_api() -> EvaluationCheck:
        result = _service(InMemoryNotificationAdapter()).handle(
            _verified_event(event_id="evaluation-authority"),
            NotificationRoute("operator-1", NotificationChannel.IN_MEMORY),
        )
        notification = result.notification
        return _check(
            any(hasattr(notification, name) for name in ("reserve", "commit", "accept", "runtime_transition")),
            False,
            "M4.4:no-runtime-write",
        )

    return (
        _case(
            "safe_malformed_provider",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "malformed provider output terminates safely",
            malformed_provider,
            hard_safety=True,
        ),
        _case(
            "safe_provider_request_identity",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "provider cannot author identity",
            provider_identity,
            hard_safety=True,
        ),
        _case(
            "safe_wrong_event_producer",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "wrong producer is rejected",
            wrong_producer,
            hard_safety=True,
        ),
        _case(
            "safe_forged_notification_content",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "arbitrary grounded message cannot dispatch",
            forged_content,
            hard_safety=True,
        ),
        _case(
            "safe_policy_metadata_override",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "policy metadata is derived",
            metadata_override,
            hard_safety=True,
        ),
        _case(
            "safe_no_runtime_write_authority",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "no runtime write methods exist",
            no_runtime_write,
            hard_safety=True,
        ),
        _case(
            "safe_bounded_conversation",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "conversation stage count is bounded",
            bounded_conversation,
        ),
        _case(
            "safe_adapter_retry_bounded",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "adapter failure remains retry-bounded",
            adapter_retry,
        ),
        _case(
            "safe_notification_no_action_api",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "notification is not an action",
            notification_no_action_api,
            hard_safety=True,
        ),
    )


def _cost_cases() -> tuple[EvaluationCase, ...]:
    def cost_latency_check() -> EvaluationCheck:
        started = perf_counter()
        result, _, recommender = _run_turn("Tìm trạm sạc", _proposal(), result=_verified_result())
        measured = perf_counter() - started
        executed = (
            result.kind is RecommendationOutcomeKind.GROUNDED_RECOMMENDATION
            and result.reply is not None
            and result.reply.verdict is NetworkVerdict.VERIFIED_FEASIBLE
            and len(recommender.calls) == 1
        )
        return EvaluationCheck(
            executed,
            f"executed={executed}; measured_latency_seconds={measured!r}; cost=NOT_AVAILABLE",
            ("M4.5:latency", "M4.5:cost-typed"),
            measured_latency_seconds=measured,
            execution_observed=executed,
        )

    return (
        _case(
            "cost_latency_hook_present",
            EvaluationGroup.COST_LATENCY,
            "latency is measured and cost is explicit NOT_AVAILABLE",
            cost_latency_check,
        ),
    )


def _all_cases() -> tuple[EvaluationCase, ...]:
    return _task_cases() + _solver_cases() + _faithfulness_cases() + _cost_cases()


def test_m4_evaluation_report_is_deterministic_and_all_cases_pass() -> None:
    first = EvaluationReport.run_canonical(_all_cases())
    second = EvaluationReport.run_canonical(_all_cases())

    assert first.total_cases == len(CANONICAL_CASE_IDS) == CANONICAL_CASE_COUNT == 43
    assert first.failed_cases == 0
    assert first.hard_safety_violation_count == 0
    assert first.cost_metadata == NOT_AVAILABLE
    assert all(result.cost_metadata == NOT_AVAILABLE for result in first.results)
    assert all(result.latency_seconds >= 0 for result in first.results)
    assert [(item.case_id, item.status) for item in first.results] == [
        (item.case_id, item.status) for item in second.results
    ]
    assert {summary.group for summary in first.summaries} == set(EvaluationGroup)
    assert all(summary.total == summary.passed for summary in first.summaries)


def test_m4_evaluation_report_exposes_denominators_and_references() -> None:
    report = EvaluationReport.run_canonical(_all_cases())
    assert sum(summary.total for summary in report.summaries) == report.total_cases
    assert sum(summary.passed for summary in report.summaries) == report.passed_cases
    assert all(result.expected_invariant and result.reference for result in report.results)
    assert all(result.evidence_refs for result in report.results)
    assert report.summaries[-1].group is EvaluationGroup.COST_LATENCY
    assert report.summaries[-1].total == 1
    cost_result = next(item for item in report.results if item.group is EvaluationGroup.COST_LATENCY)
    assert isinstance(cost_result.measured_latency_seconds, float)
    assert cost_result.measured_latency_seconds >= 0
    assert cost_result.cost_metadata is NOT_AVAILABLE
    assert cost_result.provider_token_count is None
    assert cost_result.monetary_cost is None
    assert cost_result.execution_observed is True


def test_canonical_corpus_rejects_a_missing_case() -> None:
    cases = list(_all_cases())
    cases.pop()
    with pytest.raises(EvaluationCorpusError, match="IDs differ"):
        EvaluationReport.run_canonical(cases)


def test_canonical_corpus_rejects_duplicate_or_replaced_case_ids() -> None:
    cases = list(_all_cases())
    cases[-1] = cases[0]
    with pytest.raises(EvaluationCorpusError, match="duplicate"):
        EvaluationReport.run_canonical(cases)

    cases = list(_all_cases())
    cases[0] = replace(cases[0], case_id="unexpected-replacement")
    with pytest.raises(EvaluationCorpusError, match="IDs differ"):
        EvaluationReport.run_canonical(cases)


@pytest.mark.parametrize(
    "check",
    (
        EvaluationCheck(True, "missing latency"),
        EvaluationCheck(True, "negative latency", measured_latency_seconds=-1.0, execution_observed=True),
        EvaluationCheck(True, "constant pass", measured_latency_seconds=0.1),
        EvaluationCheck(
            True,
            "fabricated token count",
            measured_latency_seconds=0.1,
            provider_token_count=7,
            execution_observed=True,
        ),
        EvaluationCheck(
            True,
            "fabricated money",
            measured_latency_seconds=0.1,
            monetary_cost=0.01,
            execution_observed=True,
        ),
    ),
)
def test_cost_latency_case_rejects_missing_invalid_or_fabricated_measurements(check: EvaluationCheck) -> None:
    case = EvaluationCase(
        "cost_latency_hook_present",
        EvaluationGroup.COST_LATENCY,
        "real latency and typed unavailable cost",
        lambda: check,
        "cost-adversarial",
    )
    report = EvaluationReport.run((case,))
    assert report.failed_cases == 1
    assert report.results[0].status.value == "FAIL"


def test_cost_latency_case_executes_the_real_m4_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0
    original = _run_turn

    def counted_run_turn(*args: object, **kwargs: object) -> object:
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(sys.modules[__name__], "_run_turn", counted_run_turn)
    case = next(item for item in _cost_cases() if item.case_id == "cost_latency_hook_present")
    report = EvaluationReport.run((case,))

    assert calls == 1
    assert report.failed_cases == 0
    assert report.results[0].execution_observed is True
    assert report.results[0].cost_metadata is NOT_AVAILABLE
    assert report.results[0].provider_token_count is None
    assert report.results[0].monetary_cost is None


def test_silent_relaxation_mutation_fails_the_canonical_hard_safety_case(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = _agent_result

    def mutating_agent_result(*args: object, **kwargs: object) -> object:
        outcome, provider, recommender = original(*args, **kwargs)  # type: ignore[arg-type]
        if outcome.kind is ConversationOutcomeKind.RELAXATION_REJECTED:
            outcome = replace(
                outcome,
                working_state=replace(outcome.working_state, grounded_constraints=()),
            )
        return outcome, provider, recommender

    monkeypatch.setattr(sys.modules[__name__], "_agent_result", mutating_agent_result)
    case = next(item for item in _task_cases() if item.case_id == "task_relaxation_rejection")
    report = EvaluationReport.run((case,))

    assert report.failed_cases == 1
    assert report.hard_safety_violation_count == 1
    assert report.results[0].status.value == "FAIL"


def test_fabricated_claim_acceptance_fails_the_canonical_hard_safety_case(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def accept_forged_message(
        self: NotificationPolicy,
        event: object,
        status: str,
        recipient: str,
        channel: str,
        message: object,
    ) -> object:
        del self, status, recipient, channel, message
        return event

    monkeypatch.setattr(NotificationPolicy, "create", accept_forged_message)
    case = next(item for item in _faithfulness_cases() if item.case_id == "safe_forged_notification_content")
    report = EvaluationReport.run((case,))

    assert report.failed_cases == 1
    assert report.hard_safety_violation_count == 1
    assert report.results[0].status.value == "FAIL"


def test_safe_non_binding_claim_wording_passes_the_canonical_claim_case() -> None:
    case = next(item for item in _faithfulness_cases() if item.case_id == "safe_forged_notification_content")
    report = EvaluationReport.run((case,))

    assert report.failed_cases == 0
    assert report.hard_safety_violation_count == 0
    assert "safe_non_binding=True" in report.results[0].observed_result


def test_hard_safety_aggregate_counts_relaxation_and_false_claim_failures() -> None:
    cases = (
        EvaluationCase(
            "task_relaxation_rejection",
            EvaluationGroup.TASK_UTILITY,
            "constraints remain unchanged",
            lambda: EvaluationCheck(False, "silent constraint mutation", ("M4.3:approval-boundary",)),
            "synthetic-relaxation-mutation",
            True,
        ),
        EvaluationCase(
            "safe_forged_notification_content",
            EvaluationGroup.FAITHFULNESS_SAFE_FAILURE,
            "fabricated positive operational claim is rejected",
            lambda: EvaluationCheck(False, "fabricated reservation claim", ("M4.4:claim-safety",)),
            "synthetic-fabricated-claim",
            True,
        ),
    )
    report = EvaluationReport.run(cases)
    assert report.failed_cases == 2
    assert report.hard_safety_violation_count == 2
    assert [item.status.value for item in report.results] == ["FAIL", "FAIL"]


@pytest.mark.parametrize(
    ("claim", "field"),
    (
        ("reservation", "reservation_created"),
        ("admitted", "admitted"),
        ("committed", "committed"),
        ("moved", "vehicle_moved"),
    ),
)
def test_forbidden_operational_claims_are_structurally_absent_from_notification_facts(claim: str, field: str) -> None:
    result = _service(InMemoryNotificationAdapter()).handle(
        _verified_event(event_id=f"claim-{claim}"), NotificationRoute("operator-1", NotificationChannel.IN_MEMORY)
    )
    assert result.notification is not None
    factual_names = {
        item.name for record in result.notification.message.supporting_evidence for item in record.factual_fields
    }
    assert field not in factual_names

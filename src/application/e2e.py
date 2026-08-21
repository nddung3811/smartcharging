"""Thin in-process composition for the normal and fault/reroute E2E flows."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum

from src.agents.m4.authoritative_state import AuthoritativeNetworkState
from src.agents.m4.contracts import (
    ActionProposal,
    AgentWorkingState,
    EvidenceKind,
    EvidenceRef,
    NetworkRecommendationEventPayload,
    OfferIdentity,
    OperationsEvent,
    OperationsEventProducer,
    OperationsEventType,
    PendingOffer,
    RuntimeTransitionEventPayload,
    VerifiedAllocation,
    create_action_proposal,
)
from src.agents.m4.conversation import ConversationAgent, ConversationTurnInput, ConversationTurnResult
from src.agents.m4.notifications import (
    NotificationDeliveryResult,
    NotificationRoute,
    ProactiveNotificationService,
)
from src.agents.m4.provider import GroundingProvider
from src.agents.m4.recommendation import RecommendationSettings, validate_result_coherence
from src.agents.m4.recommendation_flow import RecommendationAgent, RecommendationTurnInput, RecommendationTurnResult
from src.agents.m4.verdict import GroundedAgentReply, NetworkVerdict, build_grounded_reply, derive_verdict
from src.application.e2e_state import InMemoryAuthoritativeNetworkState
from src.network_offers.contracts import (
    InitialNetworkRequest,
    NetworkPolicy,
    NetworkRecommendationResult,
    NetworkSnapshotInput,
    OfferStatus,
    RerouteNetworkRequest,
    StationOffer,
    StationTravelTime,
)
from src.network_offers.coordinator import recommend_disrupted_session_reroute, recommend_initial_network
from src.network_offers.validation import validate_and_prepare_reroute
from src.runtime.orchestration import RollingSolver, process_runtime_message
from src.runtime.rolling_solver import optimize_rolling_view
from src.runtime.transitions import ChargerFaulted, RuntimeTransitionResult

InitialRecommender = Callable[[NetworkSnapshotInput, InitialNetworkRequest, int], NetworkRecommendationResult]
RerouteRecommender = Callable[[NetworkSnapshotInput, RerouteNetworkRequest, int], NetworkRecommendationResult]


class E2EIntegrationError(ValueError):
    """Application composition cannot continue without violating a frozen boundary."""


class RerouteAcceptanceKind(StrEnum):
    ACTION_PROPOSAL_CREATED = "ACTION_PROPOSAL_CREATED"
    PREVIOUS_OFFER_NOT_VERIFIED = "PREVIOUS_OFFER_NOT_VERIFIED"
    PROVEN_INFEASIBLE = "PROVEN_INFEASIBLE"
    UNRESOLVED = "UNRESOLVED"


@dataclass(frozen=True, slots=True)
class NormalE2EFlow:
    """Facade over the existing M4.2/M4.3 workflows; it adds no Agent behavior."""

    recommendation_agent: RecommendationAgent
    conversation_agent: ConversationAgent

    @classmethod
    def compose(
        cls,
        provider: GroundingProvider,
        state_owner: InMemoryAuthoritativeNetworkState,
        settings: RecommendationSettings,
        recommender: InitialRecommender = recommend_initial_network,
    ) -> NormalE2EFlow:
        return cls(
            RecommendationAgent(provider, state_owner, settings, recommender),
            ConversationAgent(state_owner, settings, recommender),
        )

    def recommend(self, turn: RecommendationTurnInput) -> RecommendationTurnResult:
        return self.recommendation_agent.run_turn(turn)

    def respond(self, turn: ConversationTurnInput) -> ConversationTurnResult:
        return self.conversation_agent.run_turn(turn)


@dataclass(frozen=True, slots=True)
class FaultNotificationResult:
    transition: RuntimeTransitionResult
    event: OperationsEvent
    delivery: NotificationDeliveryResult


def runtime_transition_to_operations_event(
    result: RuntimeTransitionResult,
    *,
    event_id: str,
    request_id: str | None,
) -> OperationsEvent:
    """Project a typed M3.2 result into the frozen trusted M4 operations event."""
    if not isinstance(result, RuntimeTransitionResult):
        raise E2EIntegrationError("operations event mapping requires a typed runtime transition")
    state = result.state
    station_id = state.station.id
    version = f"runtime:{station_id}:minute-{state.current_minute}:sequence-{state.last_event_sequence}"
    payload = RuntimeTransitionEventPayload(
        result.applied,
        result.code,
        station_id,
        state.current_minute,
        state.last_event_sequence,
    )
    return OperationsEvent(
        event_id,
        OperationsEventType.RUNTIME_TRANSITION_RESULT,
        state.current_minute,
        request_id,
        station_id,
        version,
        OperationsEventProducer.RUNTIME_STATE_MACHINE,
        payload,
        (EvidenceRef(f"runtime-transition:{event_id}", EvidenceKind.RUNTIME, version),),
    )


def process_fault_and_notify(
    state_owner: InMemoryAuthoritativeNetworkState,
    message: ChargerFaulted,
    notification_service: ProactiveNotificationService,
    route: NotificationRoute,
    *,
    event_id: str,
    request_id: str | None,
    solver: RollingSolver = optimize_rolling_view,
) -> FaultNotificationResult:
    """Preflight network coherence, then commit the typed fault and notify."""
    prior = state_owner.station_state(message.station_id)
    preparation = state_owner.prepare_runtime_transition(message.station_id, message.occurred_minute)
    transition = process_runtime_message(prior, message, solver=solver)
    if transition.applied:
        state_owner.commit_runtime_transition(transition, preparation)
    event = runtime_transition_to_operations_event(transition, event_id=event_id, request_id=request_id)
    delivery = notification_service.handle(event, route)
    return FaultNotificationResult(transition, event, delivery)


@dataclass(frozen=True, slots=True)
class RerouteTurnInput:
    """Trusted application input; demand remains authoritative in the disrupted session."""

    request_id: str
    source_station_id: str
    allowed_station_ids: tuple[str, ...] | None = None
    preferred_station_id: str | None = None
    policy: NetworkPolicy = NetworkPolicy.EARLIEST_COMPLETION


@dataclass(frozen=True, slots=True)
class RerouteOfferSet:
    turn: RerouteTurnInput
    state: AuthoritativeNetworkState
    request: RerouteNetworkRequest
    evaluation_request: InitialNetworkRequest
    result: NetworkRecommendationResult
    reply: GroundedAgentReply
    working_state: AgentWorkingState


@dataclass(frozen=True, slots=True)
class RerouteAcceptanceInput:
    """Explicit typed selection of one previously published reroute offer."""

    request_id: str
    offer_identity: OfferIdentity


@dataclass(frozen=True, slots=True)
class RerouteAcceptanceResult:
    kind: RerouteAcceptanceKind
    working_state: AgentWorkingState
    reply: GroundedAgentReply
    action_proposal: ActionProposal | None = None
    recovery_offers: tuple[PendingOffer, ...] = ()


class RerouteE2EFlow:
    """Reroute-specific M3 composition without coercing it into M4's initial API."""

    def __init__(
        self,
        state_owner: InMemoryAuthoritativeNetworkState,
        settings: RecommendationSettings,
        recommender: RerouteRecommender = recommend_disrupted_session_reroute,
    ) -> None:
        self._state_owner = state_owner
        self._settings = settings
        self._recommender = recommender

    def recommend(self, turn: RerouteTurnInput) -> RerouteOfferSet:
        state = self._state_owner.latest_network_state(turn.source_station_id)
        request = self._request(turn, state.travel_times)
        evaluation_request, _eligible = validate_and_prepare_reroute(state.snapshot, request)
        result = self._recommender(state.snapshot, request, self._settings.top_k)
        validate_result_coherence(turn.request_id, evaluation_request, state, result)
        reply = build_grounded_reply(turn.request_id, result, state.source_sequence_or_version)
        pending = _pending_reroute_offers(
            turn.request_id, state.current_minute, state.source_sequence_or_version, result
        )
        working_state = AgentWorkingState(
            current_goal=f"REROUTE:{turn.request_id}",
            grounded_constraints=(),
            pending_clarification=None,
            latest_referenced_result=reply.grounded_message.evidence_refs[0],
            pending_approval=None,
            trusted_request_id=turn.request_id,
            pending_offers=pending,
        )
        return RerouteOfferSet(turn, state, request, evaluation_request, result, reply, working_state)

    def accept(
        self,
        acceptance: RerouteAcceptanceInput,
        previous: RerouteOfferSet,
    ) -> RerouteAcceptanceResult:
        _validate_reroute_acceptance(acceptance, previous)
        fresh = self.recommend(previous.turn)
        selected = acceptance.offer_identity
        current_pending = next(
            (offer for offer in fresh.working_state.pending_offers if offer.identity == selected),
            None,
        )
        selected_result = _selected_first(fresh.result, selected.station_id)
        reply = build_grounded_reply(
            acceptance.request_id,
            selected_result,
            fresh.state.source_sequence_or_version,
        )
        if current_pending is None:
            state = replace(
                fresh.working_state,
                pending_clarification="The previous reroute is no longer verified; accept a new offer explicitly.",
                latest_action_proposal=None,
            )
            return RerouteAcceptanceResult(
                RerouteAcceptanceKind.PREVIOUS_OFFER_NOT_VERIFIED,
                state,
                fresh.reply,
                recovery_offers=fresh.working_state.pending_offers,
            )
        verdict = derive_verdict(fresh.result)
        if verdict is not NetworkVerdict.VERIFIED_FEASIBLE:
            kind = (
                RerouteAcceptanceKind.PROVEN_INFEASIBLE
                if verdict is NetworkVerdict.PROVEN_INFEASIBLE
                else RerouteAcceptanceKind.UNRESOLVED
            )
            return RerouteAcceptanceResult(kind, replace(fresh.working_state, pending_offers=()), fresh.reply)
        offer = next(item for item in fresh.result.offers if item.station_id == selected.station_id)
        proposal = _create_reroute_action_proposal(
            acceptance.request_id,
            offer,
            current_pending,
            reply,
            fresh.state.current_minute,
        )
        state = replace(
            fresh.working_state,
            pending_offers=(),
            pending_clarification=None,
            latest_action_proposal=proposal,
            latest_referenced_result=reply.grounded_message.evidence_refs[0],
        )
        return RerouteAcceptanceResult(
            RerouteAcceptanceKind.ACTION_PROPOSAL_CREATED,
            state,
            reply,
            proposal,
        )

    def _request(
        self,
        turn: RerouteTurnInput,
        travel_times: tuple[StationTravelTime, ...],
    ) -> RerouteNetworkRequest:
        return RerouteNetworkRequest(
            turn.request_id,
            turn.source_station_id,
            turn.allowed_station_ids,
            turn.preferred_station_id,
            turn.policy,
            travel_times,
            self._settings.per_station_solve_limit_seconds,
        )


def network_result_to_operations_event(
    offer_set: RerouteOfferSet,
    *,
    event_id: str,
) -> OperationsEvent:
    """Optional trusted projection for deterministic verified-reroute notification."""
    reference = offer_set.reply.grounded_message.evidence_refs[0]
    return OperationsEvent(
        event_id,
        OperationsEventType.NETWORK_RECOMMENDATION_RESULT,
        offer_set.evaluation_request.request_minute,
        offer_set.turn.request_id,
        None,
        reference.source_sequence_or_version,
        OperationsEventProducer.NETWORK_COORDINATOR,
        NetworkRecommendationEventPayload(offer_set.result),
        (
            EvidenceRef(
                f"network-reroute:{event_id}", EvidenceKind.VERIFIED_OPTIMIZER, reference.source_sequence_or_version
            ),
        ),
    )


def _pending_reroute_offers(
    request_id: str,
    current_minute: int,
    source_version: str,
    result: NetworkRecommendationResult,
) -> tuple[PendingOffer, ...]:
    return tuple(
        PendingOffer(
            OfferIdentity(request_id, offer.station_id, f"{request_id}:{offer.station_id}"),
            current_minute,
            source_version,
            EvidenceRef(f"offer:{offer.station_id}", EvidenceKind.VERIFIED_OPTIMIZER, source_version),
        )
        for offer in result.offers
    )


def _validate_reroute_acceptance(acceptance: RerouteAcceptanceInput, previous: RerouteOfferSet) -> None:
    if acceptance.request_id != previous.turn.request_id:
        raise E2EIntegrationError("reroute acceptance belongs to a different trusted request")
    if acceptance.offer_identity.request_id != acceptance.request_id:
        raise E2EIntegrationError("reroute offer identity belongs to a different request")
    if acceptance.offer_identity not in {offer.identity for offer in previous.working_state.pending_offers}:
        raise E2EIntegrationError("reroute acceptance must name an exact previously verified offer")


def _selected_first(result: NetworkRecommendationResult, station_id: str) -> NetworkRecommendationResult:
    selected = tuple(offer for offer in result.offers if offer.station_id == station_id)
    remaining = tuple(offer for offer in result.offers if offer.station_id != station_id)
    return NetworkRecommendationResult((*selected, *remaining), result.diagnostics, result.result_reason)


def _create_reroute_action_proposal(
    request_id: str,
    offer: StationOffer,
    pending: PendingOffer,
    reply: GroundedAgentReply,
    current_minute: int,
) -> ActionProposal:
    if offer.status is not OfferStatus.VERIFIED_FEASIBLE or offer.candidate_assignment is None:
        raise E2EIntegrationError("only a fresh verified reroute offer can create an ActionProposal")
    if pending.identity.station_id != offer.station_id:
        raise E2EIntegrationError("fresh reroute allocation does not match the accepted offer")
    completion = offer.completion_minute
    if completion is None:
        raise E2EIntegrationError("verified reroute offer lacks completion provenance")
    allocation = VerifiedAllocation((offer.candidate_assignment,), offer.candidate_charging_slices)
    expires_at = max(current_minute + 1, completion)
    return create_action_proposal(
        f"proposal:{request_id}:{offer.station_id}:{pending.source_sequence_or_version}",
        pending.identity,
        current_minute,
        pending.source_sequence_or_version,
        allocation,
        reply.grounded_message.supporting_evidence,
        expires_at,
        current_minute,
    )

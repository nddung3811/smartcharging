"""Explicit, bounded M4.2 workflow: no graph framework and no runtime write authority.

INPUT -> GROUND_INTENT -> (CLARIFICATION_REQUIRED) -> AUTHORITATIVE_STATE -> TOOL_POLICY
-> M3_RECOMMENDATION -> VERDICT_INTERPRETATION -> GROUNDED_MESSAGE -> DONE, with any
failure diverting to SAFE_FAILURE. Every stage runs at most once, so a turn terminates.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from src.verified_charging.agents.m4.authoritative_state import (
    AuthoritativeNetworkState,
    AuthoritativeNetworkStateProvider,
)
from src.verified_charging.agents.m4.contracts import (
    AgentFoundationError,
    AgentWorkingState,
    EvidenceKind,
    EvidenceRef,
    OfferIdentity,
    PendingOffer,
    ToolArgument,
    ToolCallProposal,
    WorkflowStage,
)
from src.verified_charging.agents.m4.grounding import (
    ClarificationRequest,
    GroundedIntent,
    GroundingOutcome,
    ground_intent,
    validate_request_id,
)
from src.verified_charging.agents.m4.provider import GroundingProvider, GroundingRequest
from src.verified_charging.agents.m4.recommendation import (
    READ_STATE_TOOL,
    RECOMMEND_TOOL,
    NetworkRecommender,
    RecommendationSettings,
    RecommendationToolResult,
    RecommendationToolset,
    encode_recommendation_arguments,
    validate_result_coherence,
)
from src.verified_charging.agents.m4.verdict import GroundedAgentReply, build_grounded_reply
from src.verified_charging.network_offers.coordinator import recommend_initial_network


class AgentWorkflowError(AgentFoundationError):
    """The bounded M4.2 turn cannot continue and must safe-fail."""


class RecommendationStage(StrEnum):
    """Explicit M4.2 workflow stages."""

    INPUT = "INPUT"
    GROUND_INTENT = "GROUND_INTENT"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    AUTHORITATIVE_STATE = "AUTHORITATIVE_STATE"
    TOOL_POLICY = "TOOL_POLICY"
    M3_RECOMMENDATION = "M3_RECOMMENDATION"
    RESULT_COHERENCE = "RESULT_COHERENCE"
    VERDICT_INTERPRETATION = "VERDICT_INTERPRETATION"
    GROUNDED_MESSAGE = "GROUNDED_MESSAGE"
    DONE = "DONE"
    SAFE_FAILURE = "SAFE_FAILURE"


class RecommendationOutcomeKind(StrEnum):
    """Terminal kinds of one bounded M4.2 turn."""

    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    GROUNDED_RECOMMENDATION = "GROUNDED_RECOMMENDATION"
    SAFE_FAILURE = "SAFE_FAILURE"


MAX_TURN_STAGES: Final = len(RecommendationStage)


@dataclass(frozen=True, slots=True)
class RecommendationTurnResult:
    """Terminal, immutable outcome of one bounded turn."""

    kind: RecommendationOutcomeKind
    stage: RecommendationStage
    visited_stages: tuple[RecommendationStage, ...]
    working_state: AgentWorkingState
    clarification: ClarificationRequest | None = None
    reply: GroundedAgentReply | None = None
    failure_reason: str | None = None
    observed_state: AuthoritativeNetworkState | None = None

    def __post_init__(self) -> None:
        if len(self.visited_stages) > MAX_TURN_STAGES:
            raise AgentWorkflowError("a bounded turn cannot exceed the stage budget")
        if len(set(self.visited_stages)) != len(self.visited_stages):
            raise AgentWorkflowError("a bounded turn cannot repeat a stage")


class _StageTrace:
    """Bounded, non-repeating stage recorder that makes non-termination impossible."""

    def __init__(self) -> None:
        self._stages: list[RecommendationStage] = []

    def enter(self, stage: RecommendationStage) -> RecommendationStage:
        if stage in self._stages:
            raise AgentWorkflowError("workflow stages cannot repeat within one turn")
        if len(self._stages) >= MAX_TURN_STAGES:
            raise AgentWorkflowError("workflow stage budget exhausted")
        self._stages.append(stage)
        return stage

    @property
    def stages(self) -> tuple[RecommendationStage, ...]:
        return tuple(self._stages)


@dataclass(frozen=True, slots=True)
class RecommendationTurnInput:
    """Trusted caller/application input; identity is separate from natural language."""

    request_id: str
    utterance: str

    def __post_init__(self) -> None:
        validate_request_id(self.request_id)
        if not isinstance(self.utterance, str) or not self.utterance.strip():
            raise AgentWorkflowError("utterance must be non-empty text")


class RecommendationAgent:
    """Bounded M4.2 agent: it grounds, clarifies, orchestrates M3 and explains evidence."""

    def __init__(
        self,
        provider: GroundingProvider,
        state_provider: AuthoritativeNetworkStateProvider,
        settings: RecommendationSettings,
        recommender: NetworkRecommender = recommend_initial_network,
    ) -> None:
        self._provider = provider
        self._state_provider = state_provider
        self._settings = settings
        self._recommender = recommender

    def run_turn(self, turn: RecommendationTurnInput) -> RecommendationTurnResult:
        """Run one bounded turn; every failure path is a safe failure, never a guess."""
        trace = _StageTrace()
        toolset = RecommendationToolset(self._state_provider, self._settings, self._recommender)
        try:
            trace.enter(RecommendationStage.INPUT)
            outcome = self._ground(turn, trace)
        except Exception as error:  # safe-failure boundary for provider and grounding faults
            return self._failure(trace, error, None, toolset, turn.utterance)
        if outcome.clarification is not None:
            return self._clarification(trace, outcome, toolset, turn.utterance)
        intent = outcome.intent
        if intent is None:
            return self._failure(
                trace, AgentWorkflowError("grounding produced no intent"), outcome, toolset, turn.utterance
            )
        try:
            tool_result = self._orchestrate(intent, outcome, toolset, trace)
            reply = self._explain(intent, outcome, tool_result, trace)
        except Exception as error:  # safe-failure boundary for tool, M3 and faithfulness faults
            return self._failure(trace, error, outcome, toolset, turn.utterance)
        trace.enter(RecommendationStage.DONE)
        return RecommendationTurnResult(
            RecommendationOutcomeKind.GROUNDED_RECOMMENDATION,
            RecommendationStage.DONE,
            trace.stages,
            _working_state(
                outcome,
                turn.utterance,
                reply.grounded_message.evidence_refs[0],
                tool_result,
            ),
            None,
            reply,
            None,
            toolset.observed_state,
        )

    def _ground(self, turn: RecommendationTurnInput, trace: _StageTrace) -> GroundingOutcome:
        trace.enter(RecommendationStage.GROUND_INTENT)
        proposal = self._provider.propose_grounding(GroundingRequest(turn.utterance))
        return ground_intent(turn.request_id, turn.utterance, proposal)

    def _orchestrate(
        self,
        intent: GroundedIntent,
        outcome: GroundingOutcome,
        toolset: RecommendationToolset,
        trace: _StageTrace,
    ) -> RecommendationToolResult:
        trace.enter(RecommendationStage.AUTHORITATIVE_STATE)
        state = self._read_state(intent, toolset)
        trace.enter(RecommendationStage.TOOL_POLICY)
        _gate_proposed_tools(outcome.tool_proposals, toolset)
        trace.enter(RecommendationStage.M3_RECOMMENDATION)
        proposal = ToolCallProposal(
            RECOMMEND_TOOL, encode_recommendation_arguments(intent, state), WorkflowStage.PROPOSE
        )
        result = toolset.policy.execute(proposal)
        if not isinstance(result, RecommendationToolResult):
            raise AgentWorkflowError("recommendation tool returned an unexpected result")
        trace.enter(RecommendationStage.RESULT_COHERENCE)
        validate_result_coherence(intent.request_id, result.request, result.state, result.result)
        return result

    def _read_state(self, intent: GroundedIntent, toolset: RecommendationToolset) -> AuthoritativeNetworkState:
        origin = intent.constraint("origin_id")
        if origin is None or not isinstance(origin.value, str):
            raise AgentWorkflowError("authoritative state read requires a grounded origin")
        proposal = ToolCallProposal(READ_STATE_TOOL, (ToolArgument("origin_id", origin.value),), WorkflowStage.OBSERVE)
        state = toolset.policy.execute(proposal)
        if not isinstance(state, AuthoritativeNetworkState):
            raise AgentWorkflowError("authoritative state tool returned an unexpected result")
        return state

    def _explain(
        self,
        intent: GroundedIntent,
        outcome: GroundingOutcome,
        tool_result: RecommendationToolResult,
        trace: _StageTrace,
    ) -> GroundedAgentReply:
        trace.enter(RecommendationStage.VERDICT_INTERPRETATION)
        version = tool_result.state.source_sequence_or_version
        trace.enter(RecommendationStage.GROUNDED_MESSAGE)
        return build_grounded_reply(intent.request_id, tool_result.result, version, outcome.note)

    def _clarification(
        self,
        trace: _StageTrace,
        outcome: GroundingOutcome,
        toolset: RecommendationToolset,
        utterance: str,
    ) -> RecommendationTurnResult:
        trace.enter(RecommendationStage.CLARIFICATION_REQUIRED)
        return RecommendationTurnResult(
            RecommendationOutcomeKind.CLARIFICATION_REQUIRED,
            RecommendationStage.CLARIFICATION_REQUIRED,
            trace.stages,
            _working_state(outcome, utterance, None),
            outcome.clarification,
            None,
            None,
            toolset.observed_state,
        )

    def _failure(
        self,
        trace: _StageTrace,
        error: Exception,
        outcome: GroundingOutcome | None,
        toolset: RecommendationToolset,
        utterance: str = "",
    ) -> RecommendationTurnResult:
        stage = RecommendationStage.SAFE_FAILURE
        try:
            trace.enter(stage)
        except AgentWorkflowError:
            pass
        return RecommendationTurnResult(
            RecommendationOutcomeKind.SAFE_FAILURE,
            stage,
            trace.stages,
            _working_state(outcome, utterance, None),
            None,
            None,
            str(error) or error.__class__.__name__,
            toolset.observed_state,
        )


def _gate_proposed_tools(proposals: tuple[ToolCallProposal, ...], toolset: RecommendationToolset) -> None:
    """Validate every provider-proposed call before anything executes; deny stops the turn."""
    for proposal in proposals:
        decision = toolset.policy.evaluate(proposal)
        if not decision.allowed:
            raise AgentWorkflowError(f"provider tool proposal denied: {decision.reason}")


def _working_state(
    outcome: GroundingOutcome | None,
    utterance: str,
    latest_result: EvidenceRef | None,
    tool_result: RecommendationToolResult | None = None,
) -> AgentWorkingState:
    """Build short-term workflow context; it never carries authoritative runtime payload."""
    if outcome is None:
        return AgentWorkingState(utterance or None, (), None, latest_result, None)
    request_id = outcome.request_id.strip()
    goal = f"{outcome.intent_kind.value}:{request_id}" if request_id else outcome.intent_kind.value
    constraints = outcome.intent.all_constraints if outcome.intent is not None else ()
    pending = outcome.clarification.question if outcome.clarification is not None else None
    pending_offers: tuple[PendingOffer, ...] = ()
    trusted_request_id = outcome.request_id
    if tool_result is not None:
        pending_offers = tuple(
            PendingOffer(
                OfferIdentity(outcome.request_id, offer.station_id, f"{outcome.request_id}:{offer.station_id}"),
                tool_result.state.current_minute,
                tool_result.state.source_sequence_or_version,
                EvidenceRef(
                    f"offer:{offer.station_id}",
                    EvidenceKind.VERIFIED_OPTIMIZER,
                    tool_result.state.source_sequence_or_version,
                ),
            )
            for offer in tool_result.result.offers
        )
    return AgentWorkingState(goal, constraints, pending, latest_result, None, trusted_request_id, pending_offers)

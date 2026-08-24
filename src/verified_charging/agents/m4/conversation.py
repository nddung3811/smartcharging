"""Bounded M4.3 acceptance, latest-state revalidation and approval workflow.

The workflow consumes only typed short-term memory from a previous verified M4.2
recommendation.  It always reads authoritative state again, calls the existing M3.3
recommendation boundary, validates result coherence, and stops at a non-binding
``ActionProposal``.  No runtime transition is exposed here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final, Protocol

from src.verified_charging.agents.m4.authoritative_state import (
    AuthoritativeNetworkState,
    AuthoritativeNetworkStateProvider,
)
from src.verified_charging.agents.m4.contracts import (
    ActionProposal,
    AgentFoundationError,
    AgentWorkingState,
    ConstraintStrength,
    EvidenceKind,
    EvidenceRef,
    GroundedConstraint,
    OfferIdentity,
    PendingApproval,
    PendingOffer,
    ToolArgument,
    ToolCallProposal,
    VerifiedAllocation,
    WorkflowStage,
    create_action_proposal,
)
from src.verified_charging.agents.m4.grounding import GroundedIntent, IntentKind, validate_request_id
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
from src.verified_charging.agents.m4.verdict import (
    GroundedAgentReply,
    NetworkVerdict,
    build_grounded_reply,
    derive_verdict,
)
from src.verified_charging.network_offers.contracts import NetworkRecommendationResult, OfferStatus, StationOffer
from src.verified_charging.network_offers.coordinator import recommend_initial_network


class ConversationWorkflowError(AgentFoundationError):
    """The M4.3 turn cannot continue without guessing or exceeding authority."""


class ConversationIntent(StrEnum):
    ACCEPT_OFFER = "ACCEPT_OFFER"
    APPROVE_RELAXATION = "APPROVE_RELAXATION"
    REJECT = "REJECT"
    REQUEST_RELAXATION = "REQUEST_RELAXATION"
    CLARIFY = "CLARIFY"


class ConversationOutcomeKind(StrEnum):
    ACTION_PROPOSAL_CREATED = "ACTION_PROPOSAL_CREATED"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    PREVIOUS_OFFER_NOT_VERIFIED = "PREVIOUS_OFFER_NOT_VERIFIED"
    PROVEN_INFEASIBLE = "PROVEN_INFEASIBLE"
    UNRESOLVED = "UNRESOLVED"
    RELAXATION_PENDING_APPROVAL = "RELAXATION_PENDING_APPROVAL"
    RELAXATION_APPLIED = "RELAXATION_APPLIED"
    RELAXATION_REJECTED = "RELAXATION_REJECTED"
    SAFE_FAILURE = "SAFE_FAILURE"


class ConversationStage(StrEnum):
    INPUT = "INPUT"
    INTERPRET = "INTERPRET"
    BIND_PENDING_IDENTITY = "BIND_PENDING_IDENTITY"
    APPLY_APPROVED_CONSTRAINTS = "APPLY_APPROVED_CONSTRAINTS"
    AUTHORITATIVE_STATE = "AUTHORITATIVE_STATE"
    M3_RECOMMENDATION = "M3_RECOMMENDATION"
    RESULT_COHERENCE = "RESULT_COHERENCE"
    RECOVERY = "RECOVERY"
    ACTION_PROPOSAL = "ACTION_PROPOSAL"
    DONE = "DONE"
    SAFE_FAILURE = "SAFE_FAILURE"


MAX_CONVERSATION_STAGES: Final = len(ConversationStage)
_YES: Final = frozenset({"ok", "okay", "yes", "y", "đồng ý", "dong y", "chấp nhận", "chap nhan"})
_NO: Final = frozenset({"no", "n", "không", "khong", "từ chối", "tu choi", "reject"})
_ACCEPT_MARKERS: Final = ("accept", "chấp nhận", "chap nhan", "chọn", "chon", "lấy", "lay")
_DEICTIC_ACCEPT_MARKERS: Final = ("phương án này", "phuong an nay", "offer này", "offer nay", "this offer")
_GENERIC_ACCEPT_PRONOUNS: Final = (" it", " this", " này", " nay")
_NEGATED_ACCEPT_PATTERNS: Final = (
    re.compile(r"\b(?:do not|don't|never)\s+(?:want to\s+)?(?:accept|choose|pick|select)\b"),
    re.compile(r"\bnot\s+(?:this offer|offer này)\b"),
    re.compile(r"\b(?:không|đừng)\s+(?:chấp nhận|chọn|lấy)\b"),
    re.compile(r"\b(?:tôi\s+)?không\s+(?:đồng ý\s+)?(?:chọn|chấp nhận|lấy)\b"),
)
_NEGATED_REJECT_PATTERNS: Final = (
    re.compile(r"\b(?:do not|don't|never)\s+reject\b"),
    re.compile(r"\b(?:không|đừng)\s+từ chối\b"),
)
_RELAX_MARKERS: Final = ("relax", "nới", "noi", "gia hạn", "gia han", "bỏ giới hạn", "bo gioi han")
_PROTECTED_RELAXATIONS: Final = frozenset({"connector_type", "origin_id", "max_power_kw"})
_RELAXABLE_CONSTRAINTS: Final = frozenset(
    {"allowed_station_ids", "preferred_station_id", "energy_deadline_minute", "required_energy_kwh"}
)
_NUMBER = re.compile(r"(?<![A-Za-z0-9_.-])(\d+(?:\.\d+)?)(?![A-Za-z0-9_.-])")


@dataclass(frozen=True, slots=True)
class RelaxationProposal:
    """Typed, non-applied change bound to one request and one current constraint."""

    approval: PendingApproval
    strength: ConstraintStrength


@dataclass(frozen=True, slots=True)
class ConversationIntentRequest:
    """Only conversational text crosses the optional provider boundary."""

    utterance: str


@dataclass(frozen=True, slots=True)
class ConversationIntentProposal:
    """Untrusted provider output with no identity, allocation, or runtime fields."""

    intent_kind: str


class ConversationIntentProvider(Protocol):
    def propose_intent(self, request: ConversationIntentRequest) -> object:
        """Return one untrusted closed-intent proposal."""
        ...


class ScriptedConversationLLM:
    """Finite offline double for the M4.3 conversational-intent boundary."""

    def __init__(self, proposals: tuple[object, ...]) -> None:
        self._proposals = proposals
        self._index = 0
        self.received: tuple[str, ...] = ()

    def propose_intent(self, request: ConversationIntentRequest) -> object:
        self.received = (*self.received, request.utterance)
        if self._index >= len(self._proposals):
            raise RuntimeError("scripted conversation budget exhausted")
        proposal = self._proposals[self._index]
        self._index += 1
        return proposal


@dataclass(frozen=True, slots=True)
class ConversationTurnInput:
    """Trusted request identity plus one utterance and prior typed working memory."""

    request_id: str
    utterance: str
    working_state: AgentWorkingState

    def __post_init__(self) -> None:
        validate_request_id(self.request_id)
        if not isinstance(self.utterance, str) or not self.utterance.strip():
            raise ConversationWorkflowError("utterance must be non-empty text")
        if not isinstance(self.working_state, AgentWorkingState):
            raise ConversationWorkflowError("conversation requires typed working state")


@dataclass(frozen=True, slots=True)
class ConversationTurnResult:
    kind: ConversationOutcomeKind
    stage: ConversationStage
    visited_stages: tuple[ConversationStage, ...]
    working_state: AgentWorkingState
    intent: ConversationIntent | None = None
    action_proposal: ActionProposal | None = None
    reply: GroundedAgentReply | None = None
    clarification: str | None = None
    recovery_offers: tuple[PendingOffer, ...] = ()
    relaxation_proposal: RelaxationProposal | None = None
    failure_reason: str | None = None
    observed_state: AuthoritativeNetworkState | None = None

    def __post_init__(self) -> None:
        if len(self.visited_stages) > MAX_CONVERSATION_STAGES:
            raise ConversationWorkflowError("conversation turn exceeded its stage budget")
        if len(self.visited_stages) != len(set(self.visited_stages)):
            raise ConversationWorkflowError("conversation turn repeated a stage")
        if self.kind is ConversationOutcomeKind.ACTION_PROPOSAL_CREATED and self.action_proposal is None:
            raise ConversationWorkflowError("proposal outcome requires an ActionProposal")
        if self.kind is not ConversationOutcomeKind.ACTION_PROPOSAL_CREATED and self.action_proposal is not None:
            raise ConversationWorkflowError("only a verified proposal outcome may carry an ActionProposal")


class _Trace:
    def __init__(self) -> None:
        self._stages: list[ConversationStage] = []

    def enter(self, stage: ConversationStage) -> None:
        if stage in self._stages or len(self._stages) >= MAX_CONVERSATION_STAGES:
            raise ConversationWorkflowError("conversation workflow stage budget exhausted")
        self._stages.append(stage)

    @property
    def stages(self) -> tuple[ConversationStage, ...]:
        return tuple(self._stages)


class ConversationAgent:
    """M4.3 orchestration with read/recommend tools only and finite turns."""

    def __init__(
        self,
        state_provider: AuthoritativeNetworkStateProvider,
        settings: RecommendationSettings,
        recommender: NetworkRecommender = recommend_initial_network,
        intent_provider: ConversationIntentProvider | None = None,
    ) -> None:
        self._state_provider = state_provider
        self._settings = settings
        self._recommender = recommender
        self._intent_provider = intent_provider

    def run_turn(self, turn: ConversationTurnInput) -> ConversationTurnResult:
        trace = _Trace()
        observed: AuthoritativeNetworkState | None = None
        try:
            trace.enter(ConversationStage.INPUT)
            _validate_state_identity(turn.request_id, turn.working_state)
            trace.enter(ConversationStage.INTERPRET)
            intent = self._interpret(turn)
            if intent is ConversationIntent.REJECT:
                return self._reject(turn, trace)
            if turn.working_state.all_pending_approvals:
                if intent is not ConversationIntent.APPROVE_RELAXATION:
                    return self._clarify(
                        turn,
                        trace,
                        intent,
                        "An exact pending relaxation must be approved or rejected explicitly.",
                    )
                return self._approve_relaxation(turn, trace)
            if intent is ConversationIntent.REQUEST_RELAXATION:
                return self._propose_relaxation(turn, trace)
            if intent is not ConversationIntent.ACCEPT_OFFER:
                return self._clarify(turn, trace, intent, "Clarify which pending offer should be accepted.")
            selected = _select_pending_offer(turn.utterance, turn.request_id, turn.working_state.pending_offers)
            if selected is None:
                return self._clarify(turn, trace, intent, "Clarify exactly one pending offer identity.")
            trace.enter(ConversationStage.BIND_PENDING_IDENTITY)
            tool_result = self._revalidate(turn.request_id, turn.working_state.grounded_constraints, trace)
            observed = tool_result.state
            return self._finish_revalidation(turn, trace, intent, selected, tool_result)
        except Exception as error:
            try:
                trace.enter(ConversationStage.SAFE_FAILURE)
            except ConversationWorkflowError:
                pass
            return ConversationTurnResult(
                ConversationOutcomeKind.SAFE_FAILURE,
                ConversationStage.SAFE_FAILURE,
                trace.stages,
                turn.working_state,
                failure_reason=str(error) or error.__class__.__name__,
                observed_state=observed,
            )

    def _interpret(self, turn: ConversationTurnInput) -> ConversationIntent:
        if self._intent_provider is None:
            return interpret_conversation_intent(turn.utterance, turn.working_state)
        proposal = self._intent_provider.propose_intent(ConversationIntentRequest(turn.utterance))
        if not isinstance(proposal, ConversationIntentProposal):
            raise ConversationWorkflowError("conversation provider must return a typed intent proposal")
        try:
            intent = ConversationIntent(proposal.intent_kind)
        except ValueError as error:
            raise ConversationWorkflowError("conversation provider returned an unknown intent") from error
        return intent

    def _revalidate(
        self,
        request_id: str,
        constraints: tuple[GroundedConstraint, ...],
        trace: _Trace,
    ) -> RecommendationToolResult:
        intent = _intent_from_constraints(request_id, constraints)
        origin = intent.constraint("origin_id")
        if origin is None or not isinstance(origin.value, str):
            raise ConversationWorkflowError("revalidation requires the grounded origin")
        toolset = RecommendationToolset(self._state_provider, self._settings, self._recommender)
        trace.enter(ConversationStage.AUTHORITATIVE_STATE)
        state = toolset.policy.execute(
            ToolCallProposal(READ_STATE_TOOL, (ToolArgument("origin_id", origin.value),), WorkflowStage.OBSERVE)
        )
        if not isinstance(state, AuthoritativeNetworkState):
            raise ConversationWorkflowError("authoritative read returned an unexpected result")
        trace.enter(ConversationStage.M3_RECOMMENDATION)
        result = toolset.policy.execute(
            ToolCallProposal(RECOMMEND_TOOL, encode_recommendation_arguments(intent, state), WorkflowStage.PROPOSE)
        )
        if not isinstance(result, RecommendationToolResult):
            raise ConversationWorkflowError("M3 recommendation returned an unexpected result")
        trace.enter(ConversationStage.RESULT_COHERENCE)
        validate_result_coherence(request_id, result.request, result.state, result.result)
        return result

    def _finish_revalidation(
        self,
        turn: ConversationTurnInput,
        trace: _Trace,
        intent: ConversationIntent,
        selected: PendingOffer,
        tool_result: RecommendationToolResult,
    ) -> ConversationTurnResult:
        verdict = derive_verdict(tool_result.result)
        current_offers = _pending_offers(turn.request_id, tool_result)
        current = next((offer for offer in current_offers if offer.identity == selected.identity), None)
        reply = build_grounded_reply(
            turn.request_id,
            _selected_first(tool_result.result, selected.identity.station_id),
            tool_result.state.source_sequence_or_version,
        )
        if current is None:
            trace.enter(ConversationStage.RECOVERY)
            state = replace(
                turn.working_state,
                pending_clarification="The previous choice is no longer verified; accept a new offer explicitly.",
                latest_referenced_result=reply.grounded_message.evidence_refs[0],
                pending_offers=current_offers,
                latest_action_proposal=None,
            )
            trace.enter(ConversationStage.DONE)
            return ConversationTurnResult(
                ConversationOutcomeKind.PREVIOUS_OFFER_NOT_VERIFIED,
                ConversationStage.DONE,
                trace.stages,
                state,
                intent,
                reply=reply,
                recovery_offers=current_offers,
                observed_state=tool_result.state,
            )
        if verdict is NetworkVerdict.PROVEN_INFEASIBLE:
            return self._nonproposal_result(turn, trace, intent, tool_result, reply, verdict)
        if verdict is NetworkVerdict.UNRESOLVED:
            return self._nonproposal_result(turn, trace, intent, tool_result, reply, verdict)
        offer = next(item for item in tool_result.result.offers if item.station_id == selected.identity.station_id)
        proposal = _create_proposal(turn.request_id, offer, tool_result, reply)
        trace.enter(ConversationStage.ACTION_PROPOSAL)
        state = replace(
            turn.working_state,
            pending_clarification=None,
            latest_referenced_result=reply.grounded_message.evidence_refs[0],
            pending_offers=(),
            latest_action_proposal=proposal,
        )
        trace.enter(ConversationStage.DONE)
        return ConversationTurnResult(
            ConversationOutcomeKind.ACTION_PROPOSAL_CREATED,
            ConversationStage.DONE,
            trace.stages,
            state,
            intent,
            proposal,
            reply,
            observed_state=tool_result.state,
        )

    def _nonproposal_result(
        self,
        turn: ConversationTurnInput,
        trace: _Trace,
        intent: ConversationIntent,
        tool_result: RecommendationToolResult,
        reply: GroundedAgentReply,
        verdict: NetworkVerdict,
    ) -> ConversationTurnResult:
        trace.enter(ConversationStage.RECOVERY)
        pending = _deterministic_relaxation(
            turn.request_id,
            turn.working_state.grounded_constraints,
            "",
            _latest_evidence_refs(turn.working_state),
        )
        pending_approval = None if pending is None else pending.approval
        state = replace(
            turn.working_state,
            pending_clarification=None,
            latest_referenced_result=reply.grounded_message.evidence_refs[0],
            pending_offers=(),
            latest_action_proposal=None,
            pending_approval=pending_approval,
            pending_approvals=() if pending_approval is None else (pending_approval,),
        )
        trace.enter(ConversationStage.DONE)
        kind = (
            ConversationOutcomeKind.PROVEN_INFEASIBLE
            if verdict is NetworkVerdict.PROVEN_INFEASIBLE
            else ConversationOutcomeKind.UNRESOLVED
        )
        return ConversationTurnResult(
            kind,
            ConversationStage.DONE,
            trace.stages,
            state,
            intent,
            reply=reply,
            relaxation_proposal=pending,
            observed_state=tool_result.state,
        )

    def _propose_relaxation(self, turn: ConversationTurnInput, trace: _Trace) -> ConversationTurnResult:
        proposal = _deterministic_relaxation(
            turn.request_id,
            turn.working_state.grounded_constraints,
            turn.utterance,
            _latest_evidence_refs(turn.working_state),
        )
        if proposal is None:
            return self._clarify(
                turn,
                trace,
                ConversationIntent.REQUEST_RELAXATION,
                "Specify one supported station, deadline, or energy relaxation exactly.",
            )
        trace.enter(ConversationStage.RECOVERY)
        state = replace(
            turn.working_state,
            pending_approval=proposal.approval,
            pending_approvals=(proposal.approval,),
            pending_clarification=None,
        )
        trace.enter(ConversationStage.DONE)
        return ConversationTurnResult(
            ConversationOutcomeKind.RELAXATION_PENDING_APPROVAL,
            ConversationStage.DONE,
            trace.stages,
            state,
            ConversationIntent.REQUEST_RELAXATION,
            relaxation_proposal=proposal,
        )

    def _approve_relaxation(self, turn: ConversationTurnInput, trace: _Trace) -> ConversationTurnResult:
        approvals = turn.working_state.all_pending_approvals
        if len(approvals) != 1:
            return self._clarify(
                turn,
                trace,
                ConversationIntent.APPROVE_RELAXATION,
                "Clarify exactly one pending approval identity.",
            )
        approval = approvals[0]
        if not _approval_matches_utterance(turn.utterance, approval):
            return self._clarify(
                turn,
                trace,
                ConversationIntent.APPROVE_RELAXATION,
                "The reply does not approve the exact pending relaxation.",
            )
        trace.enter(ConversationStage.APPLY_APPROVED_CONSTRAINTS)
        constraints = _apply_approved_relaxation(turn.working_state.grounded_constraints, approval)
        tool_result = self._revalidate(turn.request_id, constraints, trace)
        reply = build_grounded_reply(
            turn.request_id,
            tool_result.result,
            tool_result.state.source_sequence_or_version,
        )
        pending_offers = _pending_offers(turn.request_id, tool_result)
        state = replace(
            turn.working_state,
            grounded_constraints=constraints,
            pending_approval=None,
            pending_approvals=(),
            pending_clarification=None,
            latest_referenced_result=reply.grounded_message.evidence_refs[0],
            pending_offers=pending_offers,
            latest_action_proposal=None,
        )
        trace.enter(ConversationStage.DONE)
        verdict = derive_verdict(tool_result.result)
        kind = (
            ConversationOutcomeKind.RELAXATION_APPLIED
            if verdict is NetworkVerdict.VERIFIED_FEASIBLE
            else ConversationOutcomeKind.PROVEN_INFEASIBLE
            if verdict is NetworkVerdict.PROVEN_INFEASIBLE
            else ConversationOutcomeKind.UNRESOLVED
        )
        return ConversationTurnResult(
            kind,
            ConversationStage.DONE,
            trace.stages,
            state,
            ConversationIntent.APPROVE_RELAXATION,
            reply=reply,
            recovery_offers=pending_offers,
            observed_state=tool_result.state,
        )

    def _reject(self, turn: ConversationTurnInput, trace: _Trace) -> ConversationTurnResult:
        trace.enter(ConversationStage.RECOVERY)
        state = replace(
            turn.working_state,
            pending_approval=None,
            pending_approvals=(),
            pending_clarification=None,
        )
        trace.enter(ConversationStage.DONE)
        return ConversationTurnResult(
            ConversationOutcomeKind.RELAXATION_REJECTED,
            ConversationStage.DONE,
            trace.stages,
            state,
            ConversationIntent.REJECT,
        )

    def _clarify(
        self,
        turn: ConversationTurnInput,
        trace: _Trace,
        intent: ConversationIntent,
        question: str,
    ) -> ConversationTurnResult:
        trace.enter(ConversationStage.RECOVERY)
        state = replace(turn.working_state, pending_clarification=question)
        trace.enter(ConversationStage.DONE)
        return ConversationTurnResult(
            ConversationOutcomeKind.CLARIFICATION_REQUIRED,
            ConversationStage.DONE,
            trace.stages,
            state,
            intent,
            clarification=question,
        )


ApprovalAgent = ConversationAgent


def interpret_conversation_intent(utterance: str, state: AgentWorkingState) -> ConversationIntent:
    """Interpret only a closed set of conversational acts; identities stay in typed state."""
    normalized = _normalize(utterance)
    negated_accept, positive_remainder = _negated_acceptance_evidence(normalized)
    positive_accept = _has_positive_acceptance(positive_remainder)
    if negated_accept:
        return ConversationIntent.ACCEPT_OFFER if positive_accept else ConversationIntent.REJECT
    negated_reject = any(pattern.search(normalized) for pattern in _NEGATED_REJECT_PATTERNS)
    clear_reject = normalized in _NO or any(
        marker in normalized for marker in ("reject", "từ chối", "tu choi", "không đồng ý", "khong dong y")
    )
    if clear_reject and not negated_reject:
        return ConversationIntent.CLARIFY if _has_positive_acceptance(normalized) else ConversationIntent.REJECT
    if normalized in {"do not approve", "don't approve", "không phê duyệt", "khong phe duyet"}:
        return ConversationIntent.REJECT
        return ConversationIntent.REJECT
    if state.all_pending_approvals:
        if normalized in _YES or any(marker in normalized for marker in ("approve", "phê duyệt", "phe duyet")):
            return ConversationIntent.APPROVE_RELAXATION
        return ConversationIntent.CLARIFY
    if any(marker in normalized for marker in _RELAX_MARKERS):
        return ConversationIntent.REQUEST_RELAXATION
    if _has_positive_acceptance(normalized):
        return ConversationIntent.ACCEPT_OFFER
    return ConversationIntent.CLARIFY


def _negated_acceptance_evidence(normalized: str) -> tuple[bool, str]:
    """Find closed negated-accept phrases and remove only those spans from evidence."""
    spans: list[tuple[int, int]] = []
    for pattern in _NEGATED_ACCEPT_PATTERNS:
        spans.extend(match.span() for match in pattern.finditer(normalized))
    if not spans:
        return False, normalized
    chars = list(normalized)
    for start, end in spans:
        chars[start:end] = " " * (end - start)
    return True, "".join(chars)


def _has_positive_acceptance(normalized: str) -> bool:
    return normalized in _YES or any(marker in normalized for marker in _ACCEPT_MARKERS)


def _validate_state_identity(request_id: str, state: AgentWorkingState) -> None:
    if state.trusted_request_id != request_id:
        raise ConversationWorkflowError("working state does not belong to the trusted request identity")
    for offer in state.pending_offers:
        if offer.identity.request_id != request_id:
            raise ConversationWorkflowError("pending offer belongs to a different request")
    for approval in state.all_pending_approvals:
        if approval.request_id != request_id:
            raise ConversationWorkflowError("pending approval belongs to a different request")


def _intent_from_constraints(request_id: str, constraints: tuple[GroundedConstraint, ...]) -> GroundedIntent:
    hard = tuple(item for item in constraints if item.strength is ConstraintStrength.HARD)
    preferences = tuple(item for item in constraints if item.strength is ConstraintStrength.PREFERENCE)
    return GroundedIntent(IntentKind.NETWORK_RECOMMENDATION, request_id, hard, preferences)


def _select_pending_offer(
    utterance: str,
    request_id: str,
    offers: tuple[PendingOffer, ...],
) -> PendingOffer | None:
    if not offers or any(item.identity.request_id != request_id for item in offers):
        return None
    normalized = _normalize(utterance)
    positive_text, negative_text = _selection_polarity_text(normalized)
    matches = tuple(item for item in offers if _contains_pending_identity(positive_text, item))
    negative_matches = tuple(item for item in offers if _contains_pending_identity(negative_text, item))
    if set(matches) & set(negative_matches):
        return None
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        return None
    if negative_matches:
        return None
    if len(offers) == 1 and (
        normalized in _YES
        or any(marker in normalized for marker in _DEICTIC_ACCEPT_MARKERS)
        or any(marker in normalized for marker in _ACCEPT_MARKERS)
        and any(pronoun in normalized for pronoun in _GENERIC_ACCEPT_PRONOUNS)
    ):
        return offers[0]
    return None


def _selection_polarity_text(normalized: str) -> tuple[str, str]:
    """Separate simple comma-delimited positive/negative target clauses."""
    positive: list[str] = []
    negative: list[str] = []
    for clause in re.split(r"\s*[,;]\s*", normalized):
        if _starts_negative_selection(clause):
            negative.append(clause)
        else:
            positive.append(clause)
    return " ".join(positive), " ".join(negative)


def _starts_negative_selection(clause: str) -> bool:
    return clause.startswith(("not ", "don't ", "do not ", "never ", "không ", "khong ", "đừng ", "dung "))


def _contains_pending_identity(text: str, offer: PendingOffer) -> bool:
    if any(marker in text for marker in _DEICTIC_ACCEPT_MARKERS):
        return True
    return _contains_identity(text, _normalize(offer.identity.offer_id)) or any(
        _contains_identity(text, alias) for alias in _station_aliases(offer.identity.station_id)
    )


def _pending_offers(request_id: str, result: RecommendationToolResult) -> tuple[PendingOffer, ...]:
    version = result.state.source_sequence_or_version
    return tuple(
        PendingOffer(
            OfferIdentity(request_id, offer.station_id, f"{request_id}:{offer.station_id}"),
            result.state.current_minute,
            version,
            EvidenceRef(f"offer:{offer.station_id}", EvidenceKind.VERIFIED_OPTIMIZER, version),
        )
        for offer in result.result.offers
    )


def _station_aliases(station_id: str) -> tuple[str, ...]:
    normalized = _normalize(station_id)
    aliases = {normalized, normalized.replace("-", " ")}
    if normalized.startswith("station-") and len(normalized) > len("station-"):
        suffix = normalized.removeprefix("station-")
        aliases.update({suffix, f"station {suffix}", f"trạm {suffix}", f"tram {suffix}"})
    return tuple(sorted(aliases, key=len, reverse=True))


def _contains_identity(text: str, identity: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(identity)}(?![a-z0-9])", text) is not None


def _selected_first(result: NetworkRecommendationResult, station_id: str) -> NetworkRecommendationResult:
    selected = tuple(offer for offer in result.offers if offer.station_id == station_id)
    if not selected:
        return result
    remaining = tuple(offer for offer in result.offers if offer.station_id != station_id)
    return NetworkRecommendationResult((*selected, *remaining), result.diagnostics, result.result_reason)


def _create_proposal(
    request_id: str,
    offer: StationOffer,
    tool_result: RecommendationToolResult,
    reply: GroundedAgentReply,
) -> ActionProposal:
    if offer.status is not OfferStatus.VERIFIED_FEASIBLE or offer.candidate_assignment is None:
        raise ConversationWorkflowError("only a coherent verified offer can create an ActionProposal")
    identity = OfferIdentity(request_id, offer.station_id, f"{request_id}:{offer.station_id}")
    allocation = VerifiedAllocation((offer.candidate_assignment,), offer.candidate_charging_slices)
    completion = offer.completion_minute
    if completion is None:
        raise ConversationWorkflowError("verified offer lacks a completion minute")
    expires_at = max(tool_result.state.current_minute + 1, completion)
    version = tool_result.state.source_sequence_or_version
    return create_action_proposal(
        f"proposal:{request_id}:{offer.station_id}:{version}",
        identity,
        tool_result.state.current_minute,
        version,
        allocation,
        reply.grounded_message.supporting_evidence,
        expires_at,
        tool_result.state.current_minute,
    )


def _deterministic_relaxation(
    request_id: str,
    constraints: tuple[GroundedConstraint, ...],
    utterance: str,
    evidence_refs: tuple[EvidenceRef, ...],
) -> RelaxationProposal | None:
    by_name = {item.name: item for item in constraints}
    normalized = _normalize(utterance)
    requested = _requested_constraint(normalized)
    candidates = (
        (requested,)
        if requested is not None
        else (
            "allowed_station_ids",
            "preferred_station_id",
        )
    )
    for name in candidates:
        if name is None or name in _PROTECTED_RELAXATIONS or name not in _RELAXABLE_CONSTRAINTS:
            continue
        current = by_name.get(name)
        if current is None:
            continue
        proposed = _proposed_value(name, current.value, normalized)
        if proposed is None or proposed == current.value:
            continue
        approval = PendingApproval(
            f"relax:{request_id}:{name}:{repr(current.value)}:{repr(proposed)}",
            request_id,
            name,
            current.value,
            proposed,
            evidence_refs,
        )
        return RelaxationProposal(approval, current.strength)
    return None


def _requested_constraint(normalized: str) -> str | None:
    if any(item in normalized for item in ("station", "trạm", "tram")):
        return "allowed_station_ids"
    if any(item in normalized for item in ("deadline", "hạn", "han")):
        return "energy_deadline_minute"
    if any(item in normalized for item in ("energy", "năng lượng", "nang luong")):
        return "required_energy_kwh"
    if any(item in normalized for item in ("connector", "đầu nối", "dau noi")):
        return "connector_type"
    return None


def _proposed_value(
    name: str,
    old_value: str | int | float | bool | tuple[str, ...],
    normalized: str,
) -> str | int | float | bool | tuple[str, ...] | None:
    if name in {"allowed_station_ids", "preferred_station_id"}:
        return () if name == "allowed_station_ids" else ""
    match = _NUMBER.search(normalized)
    if match is None:
        return None
    number = float(match.group(1))
    if name == "energy_deadline_minute":
        if not number.is_integer() or isinstance(old_value, bool) or not isinstance(old_value, int):
            return None
        proposed = int(number)
        return proposed if proposed > old_value else None
    if name == "required_energy_kwh":
        if isinstance(old_value, bool) or not isinstance(old_value, int | float):
            return None
        return number if 0 < number < float(old_value) else None
    return None


def _approval_matches_utterance(utterance: str, approval: PendingApproval) -> bool:
    normalized = _normalize(utterance)
    if normalized in _YES:
        return True
    return _normalize(approval.approval_id) in normalized and any(
        marker in normalized for marker in ("approve", "phê duyệt", "phe duyet", "đồng ý", "dong y")
    )


def _apply_approved_relaxation(
    constraints: tuple[GroundedConstraint, ...],
    approval: PendingApproval,
) -> tuple[GroundedConstraint, ...]:
    if approval.constraint_name in _PROTECTED_RELAXATIONS or approval.constraint_name not in _RELAXABLE_CONSTRAINTS:
        raise ConversationWorkflowError("this hard or physical constraint cannot be relaxed")
    current = next((item for item in constraints if item.name == approval.constraint_name), None)
    if current is None or current.value != approval.old_value:
        raise ConversationWorkflowError("pending approval no longer matches the current constraint")
    updated: list[GroundedConstraint] = []
    for item in constraints:
        if item.name != approval.constraint_name:
            updated.append(item)
            continue
        if approval.proposed_value in {(), ""}:
            continue
        updated.append(GroundedConstraint(item.name, approval.proposed_value, item.strength))
    return tuple(updated)


def _normalize(text: str) -> str:
    return " ".join(text.casefold().strip().split())


def _latest_evidence_refs(state: AgentWorkingState) -> tuple[EvidenceRef, ...]:
    latest = state.latest_referenced_result
    return () if latest is None else (latest,)

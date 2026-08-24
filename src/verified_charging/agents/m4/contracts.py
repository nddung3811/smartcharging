"""Immutable M4.1 contracts and deterministic evidence/proposal validation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from src.verified_charging.network_offers.contracts import NetworkRecommendationResult, OfferStatus
from src.verified_charging.optimization.contracts import ChargingSlice, SessionAssignment
from src.verified_charging.runtime.models import RuntimeFailureCode


class AgentFoundationError(ValueError):
    """A deterministic M4.1 contract or evidence validation failure."""


class OperationsEventType(StrEnum):
    RUNTIME_TRANSITION_RESULT = "RUNTIME_TRANSITION_RESULT"
    NETWORK_RECOMMENDATION_RESULT = "NETWORK_RECOMMENDATION_RESULT"


class OperationsEventProducer(StrEnum):
    RUNTIME_STATE_MACHINE = "RUNTIME_STATE_MACHINE"
    NETWORK_COORDINATOR = "NETWORK_COORDINATOR"


class EvidenceKind(StrEnum):
    RUNTIME = "RUNTIME"
    VERIFIED_OPTIMIZER = "VERIFIED_OPTIMIZER"
    COUNTERFACTUAL = "COUNTERFACTUAL"


class GroundedMessageKind(StrEnum):
    CURRENT_OPERATIONAL_STATUS = "CURRENT_OPERATIONAL_STATUS"
    EXPLANATION = "EXPLANATION"
    COUNTERFACTUAL_ANALYSIS = "COUNTERFACTUAL_ANALYSIS"


class ConstraintStrength(StrEnum):
    HARD = "HARD"
    PREFERENCE = "PREFERENCE"


class WorkflowStage(StrEnum):
    OBSERVE = "OBSERVE"
    CLARIFY = "CLARIFY"
    PROPOSE = "PROPOSE"
    EXPLAIN = "EXPLAIN"


@dataclass(frozen=True, slots=True)
class RuntimeTransitionEventPayload:
    """Immutable M4 projection of an authoritative M3 runtime transition."""

    applied: bool
    failure_code: RuntimeFailureCode | None
    resulting_station_id: str
    resulting_current_minute: int
    resulting_sequence: int

    def __post_init__(self) -> None:
        if not self.resulting_station_id or self.resulting_current_minute < 0 or self.resulting_sequence < 0:
            raise AgentFoundationError("invalid runtime transition event payload")
        if self.applied != (self.failure_code is None):
            raise AgentFoundationError("runtime transition payload applied/code fields are inconsistent")


@dataclass(frozen=True, slots=True)
class NetworkRecommendationEventPayload:
    """Immutable M3 network recommendation result carried by a trusted event."""

    result: NetworkRecommendationResult

    def __post_init__(self) -> None:
        if not isinstance(self.result, NetworkRecommendationResult):
            raise AgentFoundationError("network recommendation event requires its typed M3 result")


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    evidence_id: str
    evidence_kind: EvidenceKind
    source_sequence_or_version: str

    def __post_init__(self) -> None:
        if not self.evidence_id or not self.source_sequence_or_version:
            raise AgentFoundationError("evidence identity and source version must not be empty")


@dataclass(frozen=True, slots=True)
class FactualField:
    name: str
    value: str | int | bool

    def __post_init__(self) -> None:
        if not self.name:
            raise AgentFoundationError("factual field name must not be empty")


@dataclass(frozen=True, slots=True)
class NumericalField:
    name: str
    value: float

    def __post_init__(self) -> None:
        if not self.name or not math.isfinite(self.value):
            raise AgentFoundationError("numerical fields require finite named values")


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    reference: EvidenceRef
    factual_fields: tuple[FactualField, ...] = ()
    numerical_fields: tuple[NumericalField, ...] = ()
    verified_allocation: VerifiedAllocationEvidence | None = None

    def __post_init__(self) -> None:
        _require_unique_names(self.factual_fields, "evidence factual fields")
        _require_unique_names(self.numerical_fields, "evidence numerical fields")
        if self.verified_allocation is not None and self.reference.evidence_kind is not EvidenceKind.VERIFIED_OPTIMIZER:
            raise AgentFoundationError("allocation binding requires VERIFIED_OPTIMIZER evidence")


@dataclass(frozen=True, slots=True)
class OperationsEvent:
    event_id: str
    event_type: OperationsEventType
    occurred_minute: int
    request_id: str | None
    station_id: str | None
    source_sequence_or_version: str
    producer: OperationsEventProducer
    authoritative_payload: RuntimeTransitionEventPayload | NetworkRecommendationEventPayload
    evidence_refs: tuple[EvidenceRef, ...]

    def __post_init__(self) -> None:
        if not self.event_id or self.occurred_minute < 0 or not self.source_sequence_or_version:
            raise AgentFoundationError("invalid OperationsEvent identity, minute, or source version")
        if not isinstance(self.event_type, OperationsEventType) or not isinstance(
            self.producer, OperationsEventProducer
        ):
            raise AgentFoundationError("OperationsEvent type and producer must be allowlisted")
        expected_producer, expected_payload_type = _EVENT_CONTRACTS[self.event_type]
        if self.producer is not expected_producer:
            raise AgentFoundationError("OperationsEvent producer is not trusted for its event type")
        if not isinstance(self.authoritative_payload, expected_payload_type):
            raise AgentFoundationError("OperationsEvent payload does not match its defined contract")
        if not self.evidence_refs:
            raise AgentFoundationError("OperationsEvent requires authoritative evidence references")


@dataclass(frozen=True, slots=True)
class GroundedMessage:
    message_kind: GroundedMessageKind
    evidence_refs: tuple[EvidenceRef, ...]
    evidence_kind: EvidenceKind
    factual_fields: tuple[FactualField, ...]
    numerical_fields: tuple[NumericalField, ...]
    rendered_message: str
    supporting_evidence: tuple[EvidenceRecord, ...]

    def __post_init__(self) -> None:
        if not self.evidence_refs or not self.rendered_message:
            raise AgentFoundationError("GroundedMessage requires evidence and rendered content")
        _validate_evidence_support(
            self.evidence_refs,
            self.supporting_evidence,
            self.evidence_kind,
            "GroundedMessage",
        )
        _require_unique_names(self.factual_fields, "message factual fields")
        _require_unique_names(self.numerical_fields, "message numerical fields")
        supported_facts = {
            (item.name, item.value) for record in self.supporting_evidence for item in record.factual_fields
        }
        supported_numbers = {
            (item.name, item.value) for record in self.supporting_evidence for item in record.numerical_fields
        }
        if any((item.name, item.value) not in supported_facts for item in self.factual_fields):
            raise AgentFoundationError("GroundedMessage contains an unsupported factual field")
        if any((item.name, item.value) not in supported_numbers for item in self.numerical_fields):
            raise AgentFoundationError("GroundedMessage contains an unsupported numerical field")
        if (
            self.evidence_kind is EvidenceKind.COUNTERFACTUAL
            and self.message_kind is GroundedMessageKind.CURRENT_OPERATIONAL_STATUS
        ):
            raise AgentFoundationError("counterfactual evidence cannot be current runtime truth")
        if self.rendered_message != _render_grounded_message(
            self.evidence_kind, self.factual_fields, self.numerical_fields
        ):
            raise AgentFoundationError("GroundedMessage rendered content must equal its canonical evidence rendering")


@dataclass(frozen=True, slots=True)
class OfferIdentity:
    request_id: str
    station_id: str
    offer_id: str

    def __post_init__(self) -> None:
        if not self.request_id or not self.station_id or not self.offer_id:
            raise AgentFoundationError("offer identity fields must not be empty")


@dataclass(frozen=True, slots=True)
class PendingOffer:
    """Typed reference to one offer published by a previous verified result."""

    identity: OfferIdentity
    snapshot_minute: int
    source_sequence_or_version: str
    evidence_ref: EvidenceRef

    def __post_init__(self) -> None:
        if self.snapshot_minute < 0 or not self.source_sequence_or_version:
            raise AgentFoundationError("pending offer snapshot and source version are required")
        if self.evidence_ref.evidence_kind is not EvidenceKind.VERIFIED_OPTIMIZER:
            raise AgentFoundationError("pending offer requires verified optimizer evidence")
        if self.evidence_ref.source_sequence_or_version != self.source_sequence_or_version:
            raise AgentFoundationError("pending offer evidence must match its exact source version")
        if self.evidence_ref.evidence_id != f"offer:{self.identity.station_id}":
            raise AgentFoundationError("pending offer evidence must name its exact station offer")


@dataclass(frozen=True, slots=True)
class PendingApproval:
    """Exact identity of one proposed constraint relaxation awaiting approval."""

    approval_id: str
    request_id: str
    constraint_name: str
    old_value: str | int | float | bool | tuple[str, ...]
    proposed_value: str | int | float | bool | tuple[str, ...]
    evidence_refs: tuple[EvidenceRef, ...] = ()

    def __post_init__(self) -> None:
        if not self.approval_id or not self.request_id or not self.constraint_name:
            raise AgentFoundationError("pending approval identity must not be empty")
        if not isinstance(self.old_value, (str, int, float, bool, tuple)):
            raise AgentFoundationError("pending approval old value is not typed")
        if not isinstance(self.proposed_value, (str, int, float, bool, tuple)):
            raise AgentFoundationError("pending approval proposed value is not typed")
        _validate_constraint_value(self.old_value, "pending approval old value")
        _validate_constraint_value(self.proposed_value, "pending approval proposed value")
        if self.old_value == self.proposed_value:
            raise AgentFoundationError("pending approval must describe an actual change")


@dataclass(frozen=True, slots=True)
class VerifiedAllocation:
    assignments: tuple[SessionAssignment, ...]
    charging_slices: tuple[ChargingSlice, ...]

    def __post_init__(self) -> None:
        if not self.assignments or not self.charging_slices:
            raise AgentFoundationError("verified allocation requires exact assignments and charging slices")

    @property
    def fingerprint(self) -> str:
        return _allocation_fingerprint(self.assignments, self.charging_slices)


@dataclass(frozen=True, slots=True)
class VerifiedAllocationEvidence:
    """Immutable verifier claim tying one exact allocation to one exact offer."""

    offer_identity: OfferIdentity
    allocation_fingerprint: str

    def __post_init__(self) -> None:
        if not self.allocation_fingerprint:
            raise AgentFoundationError("verified allocation evidence requires an allocation fingerprint")


@dataclass(frozen=True, slots=True)
class ActionProposal:
    """Non-binding evidence only; deliberately has no commit or runtime mutation method."""

    proposal_id: str
    request_id: str
    offer_identity: OfferIdentity
    snapshot_minute: int
    source_sequence_or_version: str
    exact_verified_allocation: VerifiedAllocation
    evidence_refs: tuple[EvidenceRef, ...]
    created_from_status: OfferStatus
    expires_at_minute: int
    validated_at_minute: int
    supporting_evidence: tuple[EvidenceRecord, ...]

    def __post_init__(self) -> None:
        if not self.proposal_id or not self.request_id or not self.source_sequence_or_version:
            raise AgentFoundationError("ActionProposal identity and source version must not be empty")
        if self.request_id != self.offer_identity.request_id:
            raise AgentFoundationError("ActionProposal request must match offer identity")
        if self.snapshot_minute < 0 or self.expires_at_minute <= self.snapshot_minute:
            raise AgentFoundationError("ActionProposal expiry must follow its snapshot")
        if not (self.snapshot_minute <= self.validated_at_minute < self.expires_at_minute):
            raise AgentFoundationError("ActionProposal must be current at its validated minute")
        if self.created_from_status is not OfferStatus.VERIFIED_FEASIBLE:
            raise AgentFoundationError("only VERIFIED_FEASIBLE evidence can create an ActionProposal")
        _validate_evidence_support(
            self.evidence_refs,
            self.supporting_evidence,
            EvidenceKind.VERIFIED_OPTIMIZER,
            "ActionProposal",
        )
        if any(
            reference.source_sequence_or_version != self.source_sequence_or_version for reference in self.evidence_refs
        ):
            raise AgentFoundationError("ActionProposal evidence must come from its exact source version")
        _validate_allocation_identity(self.exact_verified_allocation, self.offer_identity)
        if not any(
            record.reference in self.evidence_refs
            and record.verified_allocation is not None
            and record.verified_allocation.offer_identity == self.offer_identity
            and record.verified_allocation.allocation_fingerprint == self.exact_verified_allocation.fingerprint
            for record in self.supporting_evidence
        ):
            raise AgentFoundationError("ActionProposal allocation must match VERIFIED_OPTIMIZER evidence")

    def is_stale(self, current_minute: int, source_sequence_or_version: str | None = None) -> bool:
        """Pure expiry and exact-source check; no source ordering is invented."""
        return current_minute >= self.expires_at_minute or (
            source_sequence_or_version is not None and source_sequence_or_version != self.source_sequence_or_version
        )


@dataclass(frozen=True, slots=True)
class GroundedConstraint:
    name: str
    value: str | int | float | bool | tuple[str, ...]
    strength: ConstraintStrength

    def __post_init__(self) -> None:
        if not self.name:
            raise AgentFoundationError("grounded constraint name must not be empty")


@dataclass(frozen=True, slots=True)
class AgentWorkingState:
    """Short-term workflow context; it intentionally carries no runtime state payload."""

    current_goal: str | None
    grounded_constraints: tuple[GroundedConstraint, ...]
    pending_clarification: str | None
    latest_referenced_result: EvidenceRef | None
    pending_approval: PendingApproval | None
    trusted_request_id: str | None = None
    pending_offers: tuple[PendingOffer, ...] = ()
    latest_action_proposal: ActionProposal | None = None
    pending_approvals: tuple[PendingApproval, ...] = ()

    @property
    def pending_offer(self) -> PendingOffer | None:
        """Convenience view for the only pending offer, when it is unambiguous."""
        return self.pending_offers[0] if len(self.pending_offers) == 1 else None

    @property
    def all_pending_approvals(self) -> tuple[PendingApproval, ...]:
        """Return every approval identity without allowing implicit carry-forward."""
        if self.pending_approvals:
            return self.pending_approvals
        return () if self.pending_approval is None else (self.pending_approval,)


@dataclass(frozen=True, slots=True)
class ToolArgument:
    name: str
    value: str | int | float | bool | tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.name:
            raise AgentFoundationError("tool argument name must not be empty")


@dataclass(frozen=True, slots=True)
class ToolCallProposal:
    tool_name: str
    arguments: tuple[ToolArgument, ...]
    from_stage: WorkflowStage

    def __post_init__(self) -> None:
        if not self.tool_name:
            raise AgentFoundationError("tool name must not be empty")
        _require_unique_names(self.arguments, "tool arguments")


_EVENT_CONTRACTS: Final[
    dict[
        OperationsEventType,
        tuple[OperationsEventProducer, type[RuntimeTransitionEventPayload] | type[NetworkRecommendationEventPayload]],
    ]
] = {
    OperationsEventType.RUNTIME_TRANSITION_RESULT: (
        OperationsEventProducer.RUNTIME_STATE_MACHINE,
        RuntimeTransitionEventPayload,
    ),
    OperationsEventType.NETWORK_RECOMMENDATION_RESULT: (
        OperationsEventProducer.NETWORK_COORDINATOR,
        NetworkRecommendationEventPayload,
    ),
}


def build_grounded_message(
    message_kind: GroundedMessageKind,
    evidence_records: tuple[EvidenceRecord, ...],
    factual_fields: tuple[FactualField, ...] = (),
    numerical_fields: tuple[NumericalField, ...] = (),
) -> GroundedMessage:
    """Build a deterministic message after proving every field is evidence-backed."""
    if not evidence_records:
        raise AgentFoundationError("GroundedMessage requires at least one evidence record")
    evidence_kinds = {item.reference.evidence_kind for item in evidence_records}
    if len(evidence_kinds) != 1:
        raise AgentFoundationError("GroundedMessage cannot merge different evidence kinds")
    evidence_kind = next(iter(evidence_kinds))
    rendered = _render_grounded_message(evidence_kind, factual_fields, numerical_fields)
    return GroundedMessage(
        message_kind,
        tuple(record.reference for record in evidence_records),
        evidence_kind,
        factual_fields,
        numerical_fields,
        rendered,
        evidence_records,
    )


def create_action_proposal(
    proposal_id: str,
    offer_identity: OfferIdentity,
    snapshot_minute: int,
    source_sequence_or_version: str,
    exact_verified_allocation: VerifiedAllocation,
    evidence_records: tuple[EvidenceRecord, ...],
    expires_at_minute: int,
    current_minute: int,
) -> ActionProposal:
    """Create non-binding proposal evidence only when it is current and verified."""
    if current_minute >= expires_at_minute:
        raise AgentFoundationError("stale evidence cannot create an ActionProposal")
    references = tuple(record.reference for record in evidence_records)
    return ActionProposal(
        proposal_id,
        offer_identity.request_id,
        offer_identity,
        snapshot_minute,
        source_sequence_or_version,
        exact_verified_allocation,
        references,
        OfferStatus.VERIFIED_FEASIBLE,
        expires_at_minute,
        current_minute,
        evidence_records,
    )


def _require_unique_names(items: tuple[object, ...], label: str) -> None:
    names = [getattr(item, "name") for item in items]
    if len(names) != len(set(names)):
        raise AgentFoundationError(f"{label} must have unique names")


def _validate_constraint_value(value: object, label: str) -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise AgentFoundationError(f"{label} must be finite")
    if isinstance(value, tuple) and any(not isinstance(item, str) or not item for item in value):
        raise AgentFoundationError(f"{label} tuple must contain non-empty text identities")


def _validate_evidence_support(
    references: tuple[EvidenceRef, ...],
    records: tuple[EvidenceRecord, ...],
    expected_kind: EvidenceKind,
    label: str,
) -> None:
    if not records or tuple(record.reference for record in records) != references:
        raise AgentFoundationError(f"{label} evidence references must match immutable supporting evidence")
    if any(record.reference.evidence_kind is not expected_kind for record in records):
        raise AgentFoundationError(f"{label} requires {expected_kind} evidence")


def _render_grounded_message(
    evidence_kind: EvidenceKind, factual_fields: tuple[FactualField, ...], numerical_fields: tuple[NumericalField, ...]
) -> str:
    template = next((item.value for item in factual_fields if item.name == "notification_template"), None)
    ordered = [f"{item.name}={item.value}" for item in factual_fields if item.name != "notification_template"]
    ordered.extend(f"{item.name}={item.value}" for item in numerical_fields)
    context = "; ".join(ordered)
    rendered = str(template) if isinstance(template, str) else "grounded evidence available"
    if context:
        rendered = f"{rendered} | {context}" if isinstance(template, str) else context
    return f"COUNTERFACTUAL: {rendered}" if evidence_kind is EvidenceKind.COUNTERFACTUAL else rendered


def _allocation_fingerprint(
    assignments: tuple[SessionAssignment, ...], charging_slices: tuple[ChargingSlice, ...]
) -> str:
    return repr((assignments, charging_slices))


def _validate_allocation_identity(allocation: VerifiedAllocation, offer_identity: OfferIdentity) -> None:
    if any(
        item.request_id != offer_identity.request_id or item.station_id != offer_identity.station_id
        for item in allocation.assignments
    ):
        raise AgentFoundationError("ActionProposal allocation assignments must match offer request and station")
    if any(
        item.request_id != offer_identity.request_id or item.station_id != offer_identity.station_id
        for item in allocation.charging_slices
    ):
        raise AgentFoundationError("ActionProposal allocation charging slices must match offer request and station")
    assignment_chargers = {item.charger_id for item in allocation.assignments}
    if any(item.charger_id not in assignment_chargers for item in allocation.charging_slices):
        raise AgentFoundationError("ActionProposal allocation slices must use assigned M3 chargers")

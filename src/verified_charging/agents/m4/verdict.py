"""M4.2 verdict interpretation and evidence-bound explanation.

The three M3.3 verdicts are preserved exactly: a verified offer may be explained with
exact optimizer numbers, a proven-infeasible result may only be explained as hard
constraints that cannot be guaranteed, and an unresolved result may never be rendered
as infeasible. Every operator-facing sentence is project-authored — the deterministic
advisory catalogue plus one optional closed reply note — so a provider has no channel
through which to author an operational assertion at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from src.verified_charging.agents.m4.contracts import (
    AgentFoundationError,
    EvidenceKind,
    EvidenceRecord,
    EvidenceRef,
    FactualField,
    GroundedMessage,
    GroundedMessageKind,
    NumericalField,
    OfferIdentity,
    VerifiedAllocation,
    VerifiedAllocationEvidence,
    build_grounded_message,
)
from src.verified_charging.agents.m4.grounding import validate_request_id
from src.verified_charging.agents.m4.reply_notes import ReplyNote, reply_note_text
from src.verified_charging.agents.m4.text import contains_digit
from src.verified_charging.network_offers.contracts import (
    NetworkRecommendationResult,
    OfferStatus,
    StationDiagnostic,
    StationOffer,
)


class AgentVerdictError(AgentFoundationError):
    """The M3 result or the provider wording cannot be explained faithfully."""


class NetworkVerdict(StrEnum):
    """Exact M3.3 three-way verdict as surfaced by the agent."""

    VERIFIED_FEASIBLE = "VERIFIED_FEASIBLE"
    PROVEN_INFEASIBLE = "PROVEN_INFEASIBLE"
    UNRESOLVED = "UNRESOLVED"


ADVISORY_TEXTS: Final[dict[NetworkVerdict, str]] = {
    NetworkVerdict.VERIFIED_FEASIBLE: (
        "A verified feasible offer exists for the grounded hard constraints; an offer is not a reservation."
    ),
    NetworkVerdict.PROVEN_INFEASIBLE: (
        "The grounded hard constraints cannot be guaranteed under the evaluated conditions and evidence."
    ),
    NetworkVerdict.UNRESOLVED: (
        "No verified conclusion is currently available; the evaluation neither guaranteed nor ruled out "
        "the grounded hard constraints."
    ),
}
_ALLOWED_NOTES: Final[dict[NetworkVerdict, frozenset[ReplyNote]]] = {
    NetworkVerdict.VERIFIED_FEASIBLE: frozenset({ReplyNote.EVIDENCE_ONLY, ReplyNote.OFFER_IS_NOT_A_RESERVATION}),
    NetworkVerdict.PROVEN_INFEASIBLE: frozenset({ReplyNote.EVIDENCE_ONLY, ReplyNote.CONSTRAINTS_MAY_BE_RESTATED}),
    NetworkVerdict.UNRESOLVED: frozenset(
        {ReplyNote.EVIDENCE_ONLY, ReplyNote.CONSTRAINTS_MAY_BE_RESTATED, ReplyNote.RE_EVALUATION_MAY_HELP}
    ),
}


@dataclass(frozen=True, slots=True)
class GroundedAgentReply:
    """Deterministic fact rendering plus project-authored wording only.

    `note` selects one entry from the closed reply catalogue. There is no field on this
    reply through which provider prose can reach the operator, so an unsupported
    operational assertion is structurally unrepresentable rather than filtered out.
    """

    verdict: NetworkVerdict
    grounded_message: GroundedMessage
    advisory_text: str
    note: ReplyNote | None = None

    def __post_init__(self) -> None:
        if not self.advisory_text.strip():
            raise AgentVerdictError("a grounded reply requires deterministic advisory text")
        if self.advisory_text != ADVISORY_TEXTS[self.verdict]:
            raise AgentVerdictError("advisory text must come from the deterministic verdict catalogue")
        if contains_digit(self.advisory_text):
            raise AgentVerdictError("advisory prose cannot carry an operational number")
        if self.note is not None and self.note not in _ALLOWED_NOTES[self.verdict]:
            raise AgentVerdictError("selected reply note is not permitted for this verdict")

    @property
    def note_text(self) -> str | None:
        """Return the project-authored catalogue wording for the selected note, if any."""
        return None if self.note is None else reply_note_text(self.note)

    @property
    def rendered_text(self) -> str:
        """Render the deterministic advisory, the optional catalogue note, then the evidence."""
        parts = [self.advisory_text]
        note_text = self.note_text
        if note_text is not None:
            parts.append(note_text)
        parts.append(self.grounded_message.rendered_message)
        return " | ".join(parts)


def derive_verdict(result: NetworkRecommendationResult) -> NetworkVerdict:
    """Map an exact M3.3 result onto the three-way verdict without widening any claim."""
    if not isinstance(result, NetworkRecommendationResult):
        raise AgentVerdictError("verdict interpretation requires a typed M3 result")
    if result.offers:
        if any(offer.status is not OfferStatus.VERIFIED_FEASIBLE for offer in result.offers):
            raise AgentVerdictError("ranked offers must all be verified feasible")
        return NetworkVerdict.VERIFIED_FEASIBLE
    if result.diagnostics and all(item.status is OfferStatus.PROVEN_INFEASIBLE for item in result.diagnostics):
        return NetworkVerdict.PROVEN_INFEASIBLE
    return NetworkVerdict.UNRESOLVED


def build_grounded_reply(
    request_id: str,
    result: NetworkRecommendationResult,
    source_version: str,
    note: ReplyNote | None = None,
) -> GroundedAgentReply:
    """Build the evidence-bound reply for one exact M3 recommendation result.

    The identity is re-checked against the closed identifier grammar here, at the last
    boundary before it is written into evidence refs and the rendered message, so no caller
    can introduce a free-text identity into provenance.
    """
    validate_request_id(request_id)
    verdict = derive_verdict(result)
    result_record = _result_evidence(request_id, verdict, result, source_version)
    diagnostics = tuple(_diagnostic_evidence(item, source_version) for item in result.diagnostics)
    if verdict is NetworkVerdict.VERIFIED_FEASIBLE:
        offer_record = _offer_evidence(request_id, result.offers[0], source_version)
        records = (result_record, offer_record, *diagnostics)
        factual, numerical = _verified_message_fields(request_id, verdict, result.offers[0])
    else:
        records = (result_record, *diagnostics)
        factual, numerical = _diagnostic_message_fields(request_id, verdict, result)
    message = build_grounded_message(GroundedMessageKind.EXPLANATION, records, factual, numerical)
    return GroundedAgentReply(verdict, message, ADVISORY_TEXTS[verdict], note)


def _result_evidence(
    request_id: str,
    verdict: NetworkVerdict,
    result: NetworkRecommendationResult,
    source_version: str,
) -> EvidenceRecord:
    stations = ",".join(sorted(item.station_id for item in result.diagnostics))
    reasons = ",".join(sorted({item.reason_code.value for item in result.diagnostics if item.reason_code}))
    return EvidenceRecord(
        EvidenceRef(f"network-result:{request_id}", EvidenceKind.VERIFIED_OPTIMIZER, source_version),
        (
            FactualField("request_id", request_id),
            FactualField("verdict", verdict.value),
            FactualField("result_reason", result.result_reason.value if result.result_reason else "NONE"),
            FactualField("diagnostic_stations", stations),
            FactualField("diagnostic_reasons", reasons),
        ),
        (
            NumericalField("evaluated_station_count", float(len(result.diagnostics))),
            NumericalField("verified_offer_count", float(len(result.offers))),
        ),
    )


def _diagnostic_evidence(diagnostic: StationDiagnostic, source_version: str) -> EvidenceRecord:
    return EvidenceRecord(
        EvidenceRef(f"diagnostic:{diagnostic.station_id}", EvidenceKind.VERIFIED_OPTIMIZER, source_version),
        (
            FactualField("station_id", diagnostic.station_id),
            FactualField("offer_status", diagnostic.status.value),
            FactualField("reason_code", diagnostic.reason_code.value if diagnostic.reason_code else "NONE"),
            FactualField("optimization_status", diagnostic.optimization_status.value),
            FactualField("verification_status", diagnostic.verification_status.value),
            FactualField(
                "highest_proven_stage",
                diagnostic.highest_proven_stage.value if diagnostic.highest_proven_stage else "NONE",
            ),
        ),
    )


def _offer_evidence(request_id: str, offer: StationOffer, source_version: str) -> EvidenceRecord:
    assignment = offer.candidate_assignment
    charger_id = offer.planned_charger_id
    start_minute = offer.charging_start_minute
    completion_minute = offer.completion_minute
    if assignment is None or not offer.candidate_charging_slices or charger_id is None:
        raise AgentVerdictError("verified offer evidence requires the exact verified allocation")
    if start_minute is None or completion_minute is None:
        raise AgentVerdictError("verified offer evidence requires exact charging and completion minutes")
    allocation = VerifiedAllocation((assignment,), offer.candidate_charging_slices)
    identity = OfferIdentity(request_id, offer.station_id, f"{request_id}:{offer.station_id}")
    return EvidenceRecord(
        EvidenceRef(f"offer:{offer.station_id}", EvidenceKind.VERIFIED_OPTIMIZER, source_version),
        (
            FactualField("offered_station_id", offer.station_id),
            FactualField("planned_charger_id", charger_id),
            FactualField("offer_status", offer.status.value),
            FactualField("optimization_status", offer.optimization_status.value),
            FactualField("verification_status", offer.verification_status.value),
        ),
        (
            NumericalField("travel_minutes", float(offer.travel_minutes)),
            NumericalField("arrival_minute", float(offer.arrival_minute)),
            NumericalField("charging_start_minute", float(start_minute)),
            NumericalField("completion_minute", float(completion_minute)),
        ),
        VerifiedAllocationEvidence(identity, allocation.fingerprint),
    )


def _verified_message_fields(
    request_id: str, verdict: NetworkVerdict, offer: StationOffer
) -> tuple[tuple[FactualField, ...], tuple[NumericalField, ...]]:
    charger_id = offer.planned_charger_id
    start_minute = offer.charging_start_minute
    completion_minute = offer.completion_minute
    if charger_id is None or start_minute is None or completion_minute is None:
        raise AgentVerdictError("verified explanation requires exact charger and minute evidence")
    factual = (
        FactualField("request_id", request_id),
        FactualField("verdict", verdict.value),
        FactualField("offered_station_id", offer.station_id),
        FactualField("planned_charger_id", charger_id),
        FactualField("optimization_status", offer.optimization_status.value),
        FactualField("verification_status", offer.verification_status.value),
    )
    numerical = (
        NumericalField("travel_minutes", float(offer.travel_minutes)),
        NumericalField("arrival_minute", float(offer.arrival_minute)),
        NumericalField("charging_start_minute", float(start_minute)),
        NumericalField("completion_minute", float(completion_minute)),
    )
    return factual, numerical


def _diagnostic_message_fields(
    request_id: str, verdict: NetworkVerdict, result: NetworkRecommendationResult
) -> tuple[tuple[FactualField, ...], tuple[NumericalField, ...]]:
    factual = (
        FactualField("request_id", request_id),
        FactualField("verdict", verdict.value),
        FactualField("result_reason", result.result_reason.value if result.result_reason else "NONE"),
        FactualField("diagnostic_stations", ",".join(sorted(item.station_id for item in result.diagnostics))),
        FactualField(
            "diagnostic_reasons",
            ",".join(sorted({item.reason_code.value for item in result.diagnostics if item.reason_code})),
        ),
    )
    numerical = (
        NumericalField("evaluated_station_count", float(len(result.diagnostics))),
        NumericalField("verified_offer_count", float(len(result.offers))),
    )
    return factual, numerical

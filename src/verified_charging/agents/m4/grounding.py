"""Deterministic M4.2 intent and constraint grounding above the M4.1 provider boundary.

The provider proposes an untrusted structured grounding; every hard/soft decision is
adjudicated here from a closed marker lexicon so no provider output can silently
convert a hard constraint into a preference or relax one away. A recognized marker that
sits under a recognized negator is never positive evidence: it forces clarification
instead of inverting the operator's meaning.

Request identity is caller-owned.  The provider only receives the utterance and cannot
create, replace, or otherwise influence the identity that reaches M3 or evidence.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final, TypeGuard

from src.verified_charging.agents.m4.contracts import (
    AgentFoundationError,
    ConstraintStrength,
    GroundedConstraint,
    ToolCallProposal,
)
from src.verified_charging.agents.m4.reply_notes import ReplyNote, parse_reply_note
from src.verified_charging.agents.m4.text import phrase_starts, tokenize
from src.verified_charging.domain.charging import ConnectorType


class AgentGroundingError(AgentFoundationError):
    """Malformed or unfaithful grounding; the turn must safe-fail instead of guessing."""


class IntentKind(StrEnum):
    """Closed M4.2 intent vocabulary."""

    NETWORK_RECOMMENDATION = "NETWORK_RECOMMENDATION"


class StationHardness(StrEnum):
    """Deterministic adjudication of station-constraint strength from the utterance."""

    HARD = "HARD"
    PREFERENCE = "PREFERENCE"
    NEGATED = "NEGATED"
    AMBIGUOUS = "AMBIGUOUS"
    UNSTATED = "UNSTATED"


HARD_ONLY_CONSTRAINT_NAMES: Final = frozenset(
    {
        "allowed_station_ids",
        "connector_type",
        "energy_deadline_minute",
        "max_power_kw",
        "origin_id",
        "required_energy_kwh",
    }
)
PREFERENCE_ONLY_CONSTRAINT_NAMES: Final = frozenset({"preferred_station_id"})
REQUIRED_DEMAND_CONSTRAINT_NAMES: Final = frozenset(
    {
        "connector_type",
        "energy_deadline_minute",
        "max_power_kw",
        "origin_id",
        "required_energy_kwh",
    }
)
STATION_CONSTRAINT_NAMES: Final = frozenset({"allowed_station_ids", "preferred_station_id"})
AUTHORITATIVE_FIELD_NAMES: Final = frozenset(
    {
        "active_sessions",
        "allocated_power_kw",
        "arrival_minute",
        "charger_availability",
        "charger_status",
        "charging_start_minute",
        "completion_minute",
        "current_minute",
        "reference_plan",
        "request_minute",
        "site_power_cap_kw",
        "station_catalog",
        "station_state",
        "travel_minutes",
        "travel_times",
    }
)
STATION_STRENGTH_CLARIFICATION_FIELD: Final = "station_constraint_strength"
REQUEST_ID_MAX_LENGTH: Final = 64
_REQUEST_ID_GRAMMAR: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_POSITIVE_NUMBER_NAMES: Final = frozenset({"max_power_kw", "required_energy_kwh"})
_HARD_MARKERS: Final[tuple[tuple[str, ...], ...]] = (
    ("chỉ",),
    ("duy", "nhất"),
    ("bắt", "buộc"),
    ("only",),
    ("must",),
    ("exclusively",),
    ("strictly",),
)
_PREFERENCE_MARKERS: Final[tuple[tuple[str, ...], ...]] = (
    ("ưu", "tiên"),
    ("nếu", "được"),
    ("nếu", "có", "thể"),
    ("if", "possible"),
    ("prefer",),
    ("prefers",),
    ("preferably",),
    ("preferred",),
    ("ideally",),
)
_NEGATION_TOKENS: Final = frozenset(
    {
        "cannot",
        "cant",
        "chẳng",
        "chớ",
        "chả",
        "didn",
        "doesn",
        "doesnt",
        "don",
        "dont",
        "khong",
        "không",
        "neither",
        "never",
        "no",
        "nor",
        "not",
        "won",
        "wont",
        "without",
        "đừng",
    }
)
NEGATION_LOOKBEHIND: Final = 3
NEGATION_LOOKAHEAD: Final = 1
_UNREPRESENTABLE_HARDNESS: Final = frozenset(
    {StationHardness.UNSTATED, StationHardness.AMBIGUOUS, StationHardness.NEGATED}
)


@dataclass(frozen=True, slots=True)
class ProposedConstraint:
    """Untrusted provider claim; strength stays raw text until deterministic validation."""

    name: str
    value: object
    strength: str


@dataclass(frozen=True, slots=True)
class ProposedStationMention:
    """Untrusted provider claim that the utterance names a specific station."""

    station_id: str
    strength: str


@dataclass(frozen=True, slots=True)
class GroundingProposal:
    """Structured provider output; carries no authority until it is validated.

    `note` is a selection from the closed reply catalogue, never operator-facing prose, so a
    provider cannot author an operational assertion here.
    """

    intent_kind: str
    constraints: tuple[ProposedConstraint, ...] = ()
    station_mention: ProposedStationMention | None = None
    clarification_fields: tuple[str, ...] = ()
    note: str | None = None
    tool_proposals: tuple[ToolCallProposal, ...] = ()


@dataclass(frozen=True, slots=True)
class GroundedIntent:
    """Validated intent whose hard and preference constraints can never be swapped."""

    intent_kind: IntentKind
    request_id: str
    hard_constraints: tuple[GroundedConstraint, ...] = ()
    preferences: tuple[GroundedConstraint, ...] = ()

    def __post_init__(self) -> None:
        validate_request_id(self.request_id)
        _require_strength(self.hard_constraints, ConstraintStrength.HARD)
        _require_strength(self.preferences, ConstraintStrength.PREFERENCE)
        _require_hardness_vocabulary(self.hard_constraints, self.preferences)
        names = tuple(item.name for item in self.all_constraints)
        if len(set(names)) != len(names):
            raise AgentGroundingError("grounded constraint names must be unique")

    @property
    def all_constraints(self) -> tuple[GroundedConstraint, ...]:
        """Return hard constraints followed by preferences in deterministic order."""
        return (*self.hard_constraints, *self.preferences)

    def constraint(self, name: str) -> GroundedConstraint | None:
        """Return the grounded constraint with this name, if it was grounded."""
        for item in self.all_constraints:
            if item.name == name:
                return item
        return None


@dataclass(frozen=True, slots=True)
class ClarificationRequest:
    """Typed clarification; the recommendation tool must not run while one is pending."""

    missing_fields: tuple[str, ...]
    question: str

    def __post_init__(self) -> None:
        if not self.missing_fields:
            raise AgentGroundingError("clarification requires at least one missing field")
        if len(set(self.missing_fields)) != len(self.missing_fields):
            raise AgentGroundingError("clarification fields must be unique")
        if not self.question.strip():
            raise AgentGroundingError("clarification requires a question")


@dataclass(frozen=True, slots=True)
class GroundingOutcome:
    """Either a grounded intent or a clarification request, never both."""

    intent_kind: IntentKind
    request_id: str
    intent: GroundedIntent | None
    clarification: ClarificationRequest | None
    note: ReplyNote | None = None
    tool_proposals: tuple[ToolCallProposal, ...] = field(default=())

    def __post_init__(self) -> None:
        if (self.intent is None) == (self.clarification is None):
            raise AgentGroundingError("grounding must yield exactly one of intent or clarification")


def is_safe_request_id(raw: object) -> TypeGuard[str]:
    """Return whether a value lies inside the closed opaque request-identity grammar.

    The grammar is a whitelist, not a denylist: bounded length, an ASCII alphanumeric first
    character, then ASCII letters, digits, `-`, `_` and `.` only. Whitespace, `;`, `=`, `:`,
    quotes, slashes, control characters and every other separator are unrepresentable, so
    prose or a smuggled extra field can never become the identity that reaches evidence refs
    and the rendered message.
    """
    if not isinstance(raw, str) or len(raw) > REQUEST_ID_MAX_LENGTH:
        return False
    return _REQUEST_ID_GRAMMAR.fullmatch(raw) is not None


def validate_request_id(raw: object) -> str:
    """Return an identity that satisfies the closed grammar, unchanged, or refuse it.

    An unsafe identity is never trimmed, escaped, truncated or replaced by a guess: refusal
    is the only safe outcome, and the bounded workflow surfaces it as a safe failure.
    """
    if not is_safe_request_id(raw):
        raise AgentGroundingError("request identity is outside the closed M4 identifier grammar")
    return raw


def adjudicate_station_hardness(utterance: str) -> StationHardness:
    """Classify station-constraint strength from a closed marker lexicon, negation-safe.

    A marker occurrence adjacent to a recognized negator is negative evidence only, so
    "không chỉ trạm A" or "don't prefer Station A" can never restrict the feasible set or
    invert a preference. Negated and contradictory readings both stay unrepresentable and
    are resolved by clarification rather than by guessing.
    """
    tokens = tokenize(utterance)
    hard_positive, hard_negated = _marker_evidence(tokens, _HARD_MARKERS)
    preference_positive, preference_negated = _marker_evidence(tokens, _PREFERENCE_MARKERS)
    if hard_negated or preference_negated:
        if hard_positive or preference_positive:
            return StationHardness.AMBIGUOUS
        return StationHardness.NEGATED
    if hard_positive and preference_positive:
        return StationHardness.AMBIGUOUS
    if hard_positive:
        return StationHardness.HARD
    if preference_positive:
        return StationHardness.PREFERENCE
    return StationHardness.UNSTATED


def _marker_evidence(tokens: tuple[str, ...], markers: tuple[tuple[str, ...], ...]) -> tuple[bool, bool]:
    """Return whether this marker group occurs positively and whether it occurs negated."""
    positive = False
    negated = False
    for phrase in markers:
        for start in phrase_starts(tokens, phrase):
            if _is_negated(tokens, start, len(phrase)):
                negated = True
            else:
                positive = True
    return positive, negated


def _is_negated(tokens: tuple[str, ...], start: int, span: int) -> bool:
    """Return whether a bounded window around one marker occurrence carries a negator."""
    before = tokens[max(0, start - NEGATION_LOOKBEHIND) : start]
    after = tokens[start + span : start + span + NEGATION_LOOKAHEAD]
    return any(token in _NEGATION_TOKENS for token in (*before, *after))


def ground_intent(request_id: object, utterance: str, proposal: object) -> GroundingOutcome:
    """Validate a provider grounding proposal into a typed intent or clarification request."""
    if not isinstance(utterance, str) or not utterance.strip():
        raise AgentGroundingError("utterance must be non-empty text")
    if not isinstance(proposal, GroundingProposal):
        raise AgentGroundingError("provider must return a typed grounding proposal")
    intent_kind = _validated_intent_kind(proposal.intent_kind)
    trusted_request_id = validate_request_id(request_id)
    demand = _validated_demand_constraints(proposal.constraints)
    note = parse_reply_note(proposal.note)
    tool_proposals = _validated_tool_proposals(proposal.tool_proposals)
    station, station_gap = _ground_station(utterance, proposal.station_mention)
    grounded_names = {item.name for item in demand} | ({station.name} if station is not None else set())
    missing = _missing_fields(trusted_request_id, grounded_names, station_gap, proposal.clarification_fields)
    if missing:
        clarification = ClarificationRequest(missing, _clarification_question(missing))
        return GroundingOutcome(intent_kind, trusted_request_id, None, clarification, note, tool_proposals)
    hard = (*demand, *_station_of_strength(station, ConstraintStrength.HARD))
    preferences = _station_of_strength(station, ConstraintStrength.PREFERENCE)
    intent = GroundedIntent(intent_kind, trusted_request_id, hard, preferences)
    return GroundingOutcome(intent_kind, trusted_request_id, intent, None, note, tool_proposals)


def _station_of_strength(
    station: GroundedConstraint | None, strength: ConstraintStrength
) -> tuple[GroundedConstraint, ...]:
    if station is None or station.strength is not strength:
        return ()
    return (station,)


def _ground_station(utterance: str, mention: object) -> tuple[GroundedConstraint | None, str | None]:
    hardness = adjudicate_station_hardness(utterance)
    if mention is None:
        if hardness is StationHardness.UNSTATED:
            return None, None
        return None, STATION_STRENGTH_CLARIFICATION_FIELD
    if not isinstance(mention, ProposedStationMention):
        raise AgentGroundingError("station mention must be a typed proposal")
    if not isinstance(mention.station_id, str) or not mention.station_id.strip():
        raise AgentGroundingError("station mention requires a station identity")
    if hardness in _UNREPRESENTABLE_HARDNESS:
        return None, STATION_STRENGTH_CLARIFICATION_FIELD
    expected = ConstraintStrength.HARD if hardness is StationHardness.HARD else ConstraintStrength.PREFERENCE
    if _validated_strength(mention.strength) is not expected:
        raise AgentGroundingError("proposed station strength contradicts deterministic adjudication")
    if expected is ConstraintStrength.HARD:
        return GroundedConstraint("allowed_station_ids", (mention.station_id,), expected), None
    return GroundedConstraint("preferred_station_id", mention.station_id, expected), None


def _missing_fields(
    request_id: str,
    grounded_names: set[str],
    station_gap: str | None,
    proposed_fields: object,
) -> tuple[str, ...]:
    missing: set[str] = set(REQUIRED_DEMAND_CONSTRAINT_NAMES - grounded_names)
    if not request_id.strip():
        missing.add("request_id")
    if station_gap is not None:
        missing.add(station_gap)
    missing.update(_answerable_clarification_fields(proposed_fields, grounded_names))
    return tuple(sorted(missing))


def _answerable_clarification_fields(proposed_fields: object, grounded_names: set[str]) -> set[str]:
    """Drop provider clarifications already answered by grounding or authoritative state."""
    if not isinstance(proposed_fields, tuple):
        raise AgentGroundingError("clarification fields must be a tuple")
    answerable: set[str] = set()
    for candidate in proposed_fields:
        if not isinstance(candidate, str) or not candidate.strip():
            raise AgentGroundingError("clarification fields must be non-empty text")
        if candidate in AUTHORITATIVE_FIELD_NAMES or candidate in grounded_names:
            continue
        answerable.add(candidate)
    return answerable


def _clarification_question(fields: tuple[str, ...]) -> str:
    return "Please confirm the following before a recommendation can be requested: " + ", ".join(fields)


def _validated_intent_kind(raw: object) -> IntentKind:
    if not isinstance(raw, str):
        raise AgentGroundingError("intent kind must be text")
    try:
        return IntentKind(raw)
    except ValueError as error:
        raise AgentGroundingError("intent kind is not in the M4.2 vocabulary") from error


def _validated_strength(raw: object) -> ConstraintStrength:
    if not isinstance(raw, str):
        raise AgentGroundingError("constraint strength must be text")
    try:
        return ConstraintStrength(raw)
    except ValueError as error:
        raise AgentGroundingError("constraint strength is not in the typed vocabulary") from error


def _validated_demand_constraints(constraints: object) -> tuple[GroundedConstraint, ...]:
    if not isinstance(constraints, tuple):
        raise AgentGroundingError("grounding constraints must be a tuple")
    grounded: list[GroundedConstraint] = []
    seen: set[str] = set()
    for item in constraints:
        if not isinstance(item, ProposedConstraint):
            raise AgentGroundingError("grounding constraints must be typed proposals")
        name = _validated_constraint_name(item.name)
        if name in seen:
            raise AgentGroundingError("grounded constraint names must be unique")
        seen.add(name)
        if _validated_strength(item.strength) is not ConstraintStrength.HARD:
            raise AgentGroundingError("typed demand constraints must remain hard constraints")
        grounded.append(GroundedConstraint(name, _coerced_value(name, item.value), ConstraintStrength.HARD))
    return tuple(grounded)


def _validated_constraint_name(raw: object) -> str:
    if not isinstance(raw, str):
        raise AgentGroundingError("constraint name must be text")
    if raw in AUTHORITATIVE_FIELD_NAMES:
        raise AgentGroundingError("authoritative runtime fields cannot be grounded from language")
    if raw in STATION_CONSTRAINT_NAMES:
        raise AgentGroundingError("station constraints must be adjudicated from the utterance")
    if raw not in REQUIRED_DEMAND_CONSTRAINT_NAMES:
        raise AgentGroundingError("constraint name is not in the M4.2 grounding vocabulary")
    return raw


def _validated_tool_proposals(raw: object) -> tuple[ToolCallProposal, ...]:
    if not isinstance(raw, tuple):
        raise AgentGroundingError("tool proposals must be a tuple")
    for item in raw:
        if not isinstance(item, ToolCallProposal):
            raise AgentGroundingError("tool proposals must be typed tool call proposals")
    return raw


def _coerced_value(name: str, value: object) -> str | int | float | bool | tuple[str, ...]:
    if name in _POSITIVE_NUMBER_NAMES:
        return _coerced_positive_number(name, value)
    if name == "energy_deadline_minute":
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise AgentGroundingError("energy_deadline_minute must be a non-negative integer minute")
        return value
    if name == "connector_type":
        return _coerced_connector(value)
    if not isinstance(value, str) or not value.strip():
        raise AgentGroundingError(f"{name} must be a non-empty identifier")
    return value


def _coerced_positive_number(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise AgentGroundingError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise AgentGroundingError(f"{name} must be finite and positive")
    return number


def _coerced_connector(value: object) -> str:
    if not isinstance(value, str):
        raise AgentGroundingError("connector_type must be text")
    try:
        return ConnectorType(value).value
    except ValueError as error:
        raise AgentGroundingError("connector_type is not a simulated connector") from error


def _require_strength(constraints: tuple[GroundedConstraint, ...], strength: ConstraintStrength) -> None:
    if any(item.strength is not strength for item in constraints):
        raise AgentGroundingError(f"constraint group must hold only {strength.value} constraints")


def _require_hardness_vocabulary(
    hard: tuple[GroundedConstraint, ...], preferences: tuple[GroundedConstraint, ...]
) -> None:
    if any(item.name in PREFERENCE_ONLY_CONSTRAINT_NAMES for item in hard):
        raise AgentGroundingError("a preference-only constraint can never become a hard constraint")
    if any(item.name in HARD_ONLY_CONSTRAINT_NAMES for item in preferences):
        raise AgentGroundingError("a hard-only constraint can never become a preference")

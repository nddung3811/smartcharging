"""Closed catalogue of project-authored reply wording for M4.2.

A provider may only *select* a code from this catalogue; it can never author operator-facing
prose. Every sentence the operator reads is therefore written here, deterministically, and
carries no operational assertion, no station claim, no number and no commitment. This is a
structural boundary, not a denylist: unknown wording cannot be represented at all.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

from src.verified_charging.agents.m4.contracts import AgentFoundationError
from src.verified_charging.agents.m4.text import contains_digit


class ReplyNoteError(AgentFoundationError):
    """The provider selected wording outside the closed M4.2 reply catalogue."""


class ReplyNote(StrEnum):
    """Closed set of selectable, non-operational reply notes."""

    EVIDENCE_ONLY = "EVIDENCE_ONLY"
    OFFER_IS_NOT_A_RESERVATION = "OFFER_IS_NOT_A_RESERVATION"
    CONSTRAINTS_MAY_BE_RESTATED = "CONSTRAINTS_MAY_BE_RESTATED"
    RE_EVALUATION_MAY_HELP = "RE_EVALUATION_MAY_HELP"


REPLY_NOTE_TEXTS: Final[dict[ReplyNote, str]] = {
    ReplyNote.EVIDENCE_ONLY: "Every detail below is taken from the recorded evaluation evidence and nothing else.",
    ReplyNote.OFFER_IS_NOT_A_RESERVATION: (
        "This is an evaluation result only; it is not a reservation, an admission or a commitment."
    ),
    ReplyNote.CONSTRAINTS_MAY_BE_RESTATED: (
        "You may restate the request with different hard constraints and ask for another evaluation."
    ),
    ReplyNote.RE_EVALUATION_MAY_HELP: "Asking for a fresh evaluation later may reach a verified conclusion.",
}


def reply_note_text(note: ReplyNote) -> str:
    """Return the project-authored wording for a catalogue note."""
    if not isinstance(note, ReplyNote):
        raise ReplyNoteError("reply note must be a catalogue member")
    return REPLY_NOTE_TEXTS[note]


def parse_reply_note(raw: object) -> ReplyNote | None:
    """Validate an untrusted provider selection; free-form prose can never be represented."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ReplyNoteError("reply note must be a catalogue code")
    try:
        return ReplyNote(raw)
    except ValueError as error:
        raise ReplyNoteError("reply note is not in the closed M4.2 reply catalogue") from error


def _validate_catalogue() -> None:
    """Prove at import time that the catalogue itself carries no number and no gap."""
    for note in ReplyNote:
        text = REPLY_NOTE_TEXTS.get(note)
        if text is None or not text.strip() or contains_digit(text):
            raise ReplyNoteError("every reply note requires digit-free catalogue wording")


_validate_catalogue()

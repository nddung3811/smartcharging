"""Provider-agnostic grounding boundary for the verified decision workflow."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from src.verified_decision_agent.grounding import GroundingProposal


@dataclass(frozen=True, slots=True)
class GroundingRequest:
    """Only the operator utterance crosses the boundary; runtime truth never does."""

    utterance: str


class GroundingProvider(Protocol):
    """Provider boundary for structured M4.2 grounding; the output carries no authority."""

    def propose_grounding(self, request: GroundingRequest) -> GroundingProposal:
        """Return an untrusted structured grounding proposal for deterministic validation."""


class ScriptedGroundingLLM:
    """Deterministic test double; deliberately has no vendor SDK, API key or network path."""

    def __init__(self, proposals: tuple[GroundingProposal, ...]) -> None:
        self._proposals = proposals
        self._index = 0
        self.received: tuple[str, ...] = ()

    def propose_grounding(self, request: GroundingRequest) -> GroundingProposal:
        self.received = (*self.received, request.utterance)
        if self._index >= len(self._proposals):
            raise RuntimeError("scripted grounding budget exhausted")
        proposal = self._proposals[self._index]
        self._index += 1
        return proposal

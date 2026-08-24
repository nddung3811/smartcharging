"""Provider-agnostic, offline-only scripted boundary for M4 workflows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from src.verified_charging.agents.m4.contracts import ToolCallProposal
from src.verified_charging.agents.m4.grounding import GroundingProposal


@dataclass(frozen=True, slots=True)
class AgentPrompt:
    goal: str


@dataclass(frozen=True, slots=True)
class AgentResponse:
    rendered_text: str
    tool_proposals: tuple[ToolCallProposal, ...] = ()


class AgentProvider(Protocol):
    def respond(self, prompt: AgentPrompt) -> AgentResponse:
        """Return a structured response without owning tool execution."""


class ScriptedLLM:
    """Deterministic test double; deliberately has no vendor SDK, API key or network path."""

    def __init__(self, responses: tuple[AgentResponse, ...]) -> None:
        self._responses = responses
        self._index = 0

    def respond(self, prompt: AgentPrompt) -> AgentResponse:
        del prompt
        if self._index >= len(self._responses):
            raise RuntimeError("scripted LLM response budget exhausted")
        response = self._responses[self._index]
        self._index += 1
        return response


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

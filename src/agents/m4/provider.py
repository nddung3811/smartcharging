"""Provider-agnostic, offline-only scripted boundary for future M4 workflows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from src.agents.m4.contracts import ToolCallProposal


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

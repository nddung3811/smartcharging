"""Deterministic pre-execution tool allowlist and workflow-transition policy."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from src.verified_charging.agents.m4.contracts import (
    ToolArgument,
    ToolCallProposal,
    WorkflowStage,
)

ArgumentValidator = Callable[[tuple[ToolArgument, ...]], bool]
ToolHandler = Callable[[tuple[ToolArgument, ...]], object]

DENIED_RUNTIME_TOOL_NAMES = frozenset(
    {
        "SessionAdmitted",
        "VehicleConnected",
        "VehicleDeparted",
        "ChargerFaulted",
        "ChargerRecovered",
        "VehicleRelocated",
        "runtime_commit",
        "runtime_mutation",
    }
)


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    allowed_from_stages: frozenset[WorkflowStage]
    validate_arguments: ArgumentValidator
    handler: ToolHandler


@dataclass(frozen=True, slots=True)
class ToolPolicyDecision:
    allowed: bool
    reason: str | None


class ToolPolicy:
    """Rejects unknown, malformed and transition-invalid proposals before execution."""

    def __init__(self, definitions: tuple[ToolDefinition, ...]) -> None:
        names = [definition.name for definition in definitions]
        if len(names) != len(set(names)):
            raise ValueError("tool policy definitions must have unique names")
        if any(name in DENIED_RUNTIME_TOOL_NAMES for name in names):
            raise ValueError("runtime transition tools are forbidden in M4.1")
        self._definitions = {definition.name: definition for definition in definitions}

    def evaluate(self, proposal: ToolCallProposal) -> ToolPolicyDecision:
        if proposal.tool_name in DENIED_RUNTIME_TOOL_NAMES:
            return ToolPolicyDecision(False, "runtime write tools are forbidden")
        definition = self._definitions.get(proposal.tool_name)
        if definition is None:
            return ToolPolicyDecision(False, "tool is not allowlisted")
        if proposal.from_stage not in definition.allowed_from_stages:
            return ToolPolicyDecision(False, "tool is not allowed from this workflow stage")
        try:
            valid_arguments = definition.validate_arguments(proposal.arguments)
        except (TypeError, ValueError):
            valid_arguments = False
        if not valid_arguments:
            return ToolPolicyDecision(False, "tool arguments failed deterministic validation")
        return ToolPolicyDecision(True, None)

    def execute(self, proposal: ToolCallProposal) -> object:
        decision = self.evaluate(proposal)
        if not decision.allowed:
            raise PermissionError(decision.reason)
        return self._definitions[proposal.tool_name].handler(proposal.arguments)

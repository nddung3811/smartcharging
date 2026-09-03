"""Typed public capability surface and deterministic tool-call policy."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.agents.schemas import StationResultSelection
from src.agents.state import AgentState

AgentToolName = Literal[
    "list_user_vehicles",
    "create_charging_request",
    "update_charging_request",
    "optimize_charging_request",
    "select_verified_offer",
    "view_charging_schedule",
    "find_nearby_stations",
    "get_station_realtime",
    "get_directions",
    "station_assistance",
    "cancel_charging_request",
    "request_sensitive_action",
    "estimate_charging_cost",
    "explain_verified_offer",
    "compare_charging_strategies",
    "get_live_session_status",
    "get_charging_spend_summary",
    "get_vehicle_range_estimate",
]

AGENT_TOOL_NAMES: frozenset[str] = frozenset(AgentToolName.__args__)
MAX_AGENT_TOOL_CALLS = 5


class AgentToolArguments(BaseModel):
    """Closed union of user-supplied values accepted by public capabilities."""

    model_config = ConfigDict(extra="forbid")

    charging_request_id: UUID | None = None
    charging_schedule_id: UUID | None = None
    charging_session_id: UUID | None = None
    offer_id: UUID | None = None
    station_id: UUID | None = None
    station_query: str | None = Field(default=None, max_length=200)
    current_soc: int | None = Field(default=None, ge=0, le=100)
    target_soc: int | None = Field(default=None, ge=0, le=100)
    departure_time: datetime | None = None
    charge_immediately: bool | None = None
    radius_km: Decimal | None = Field(default=None, gt=0, le=200)
    limit: int | None = Field(default=None, ge=1, le=10)
    offer_ordinal: int | None = Field(default=None, ge=1, le=10)
    vehicle_ordinal: int | None = Field(default=None, ge=1, le=10)
    date_from: datetime | None = None
    date_to: datetime | None = None
    result_selection: StationResultSelection | None = None
    scope: Literal["current", "history"] | None = None
    action_type: Literal["reduce_power", "pause_charging", "stop_charging", "reschedule"] | None = None
    proposed_power_kw: Decimal | None = Field(default=None, ge=0)
    proposed_value: dict[str, Any] | None = None
    reason: str | None = Field(default=None, max_length=500)


class AgentDecision(BaseModel):
    """The only output accepted from the reasoning model."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["tool_call", "clarification", "final_answer", "out_of_scope"]
    tool_name: AgentToolName | None = None
    arguments: AgentToolArguments = Field(default_factory=AgentToolArguments)
    # Deterministic read workflows may legitimately return a multi-item
    # history longer than a model-facing prompt field. Do not re-reject that
    # trusted response when the planner finalizes the turn.
    message: str | None = Field(default=None, max_length=16_000)

    @model_validator(mode="before")
    @classmethod
    def normalize_provider_shape(cls, value: Any) -> Any:
        if not isinstance(value, Mapping):
            return value
        payload = dict(value)
        payload["arguments"] = payload.get("arguments") or {}
        if payload.get("kind") == "tool_call":
            payload["message"] = None
        elif payload.get("kind") in {"clarification", "final_answer", "out_of_scope"}:
            payload["tool_name"] = None
            payload["arguments"] = {}
            if payload.get("kind") == "out_of_scope":
                payload["message"] = None
        return payload

    @model_validator(mode="after")
    def validate_shape(self) -> AgentDecision:
        if self.kind == "tool_call":
            if self.tool_name is None:
                raise ValueError("tool_call requires tool_name")
            if self.message is not None:
                raise ValueError("tool_call must not carry a user-facing message")
        elif self.kind in {"clarification", "final_answer"}:
            if self.tool_name is not None:
                raise ValueError("only tool_call may carry tool_name")
            if not self.message or not self.message.strip():
                raise ValueError(f"{self.kind} requires a non-empty message")
        elif self.tool_name is not None or self.message is not None:
            raise ValueError("out_of_scope must not carry model-authored content")
        return self


@dataclass(frozen=True, slots=True)
class AgentToolPolicyDecision:
    allowed: bool
    error_code: str | None = None
    reason: str | None = None
    fingerprint: str | None = None
    rejected_arguments: tuple[str, ...] = ()


_ALLOWED_ARGUMENTS: dict[str, frozenset[str]] = {
    "list_user_vehicles": frozenset(),
    "create_charging_request": frozenset(
        {"station_id", "station_query", "current_soc", "target_soc", "departure_time", "charge_immediately"}
    ),
    "update_charging_request": frozenset({"charging_request_id", "target_soc", "departure_time"}),
    "optimize_charging_request": frozenset({"charging_request_id"}),
    "select_verified_offer": frozenset({"offer_ordinal"}),
    "view_charging_schedule": frozenset({"charging_request_id", "charging_schedule_id", "scope"}),
    "find_nearby_stations": frozenset({"radius_km", "limit", "result_selection"}),
    "get_station_realtime": frozenset({"station_id", "station_query"}),
    "get_directions": frozenset({"station_id", "station_query"}),
    "station_assistance": frozenset({"current_soc", "radius_km", "station_id", "station_query", "vehicle_ordinal"}),
    "cancel_charging_request": frozenset({"charging_request_id"}),
    "request_sensitive_action": frozenset(
        {
            "charging_session_id",
            "action_type",
            "proposed_power_kw",
            "proposed_value",
            "reason",
        }
    ),
    "estimate_charging_cost": frozenset(
        {"current_soc", "target_soc", "station_id", "station_query", "vehicle_ordinal"}
    ),
    "explain_verified_offer": frozenset({"offer_id", "offer_ordinal"}),
    "compare_charging_strategies": frozenset({"charging_request_id"}),
    "get_live_session_status": frozenset({"vehicle_ordinal"}),
    "get_charging_spend_summary": frozenset({"date_from", "date_to"}),
    "get_vehicle_range_estimate": frozenset({"current_soc", "vehicle_ordinal"}),
}


class AgentToolPolicy:
    """Validate model-proposed capabilities before any execution."""

    def evaluate(self, state: AgentState, decision: AgentDecision) -> AgentToolPolicyDecision:
        if decision.kind != "tool_call" or decision.tool_name not in AGENT_TOOL_NAMES:
            return AgentToolPolicyDecision(False, "invalid_tool_proposal", "invalid tool proposal")
        if state.get("trigger_source") == "system":
            return AgentToolPolicyDecision(
                False, "system_tool_call_forbidden", "system events cannot invoke conversational tools"
            )
        if int(state.get("agent_tool_steps", 0)) >= MAX_AGENT_TOOL_CALLS:
            return AgentToolPolicyDecision(False, "tool_budget_exhausted", "tool-call budget exhausted")

        arguments = decision.arguments.model_dump(mode="json", exclude_none=True)
        unexpected = tuple(sorted(set(arguments) - _ALLOWED_ARGUMENTS[decision.tool_name]))
        if unexpected:
            return AgentToolPolicyDecision(
                False,
                "unsupported_arguments",
                "tool received arguments outside its public schema",
                rejected_arguments=unexpected,
            )
        if (
            decision.tool_name == "request_sensitive_action"
            and not arguments.get("action_type")
            and not state.get("sensitive_action_draft")
        ):
            return AgentToolPolicyDecision(
                False,
                "missing_required_argument",
                "sensitive action requires an explicit action_type",
            )
        fingerprint = json.dumps(
            {"tool_name": decision.tool_name, "arguments": arguments},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        if fingerprint in state.get("agent_tool_history", []):
            return AgentToolPolicyDecision(
                False,
                "duplicate_tool_call",
                "identical tool call already executed in this turn",
            )
        return AgentToolPolicyDecision(True, fingerprint=fingerprint)


def planned_arguments(state: AgentState, tool_name: str) -> dict[str, Any] | None:
    """Return arguments only for the policy-selected capability."""

    decision = state.get("agent_decision") or {}
    if decision.get("kind") != "tool_call" or decision.get("tool_name") != tool_name:
        return None
    value = state.get("planned_tool_arguments")
    return dict(value) if isinstance(value, dict) else {}


__all__ = [
    "AGENT_TOOL_NAMES",
    "MAX_AGENT_TOOL_CALLS",
    "AgentDecision",
    "AgentToolArguments",
    "AgentToolName",
    "AgentToolPolicy",
    "AgentToolPolicyDecision",
    "planned_arguments",
]

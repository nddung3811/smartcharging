"""Recommendation, accepted-plan, and validation result contracts."""

import math
from dataclasses import dataclass
from enum import StrEnum


class RecommendationReasonCode(StrEnum):
    TRAVEL_TIME = "TRAVEL_TIME"
    CURRENT_LOAD = "CURRENT_LOAD"
    ESTIMATED_COMPLETION = "ESTIMATED_COMPLETION"


class ConstraintViolationCode(StrEnum):
    CONNECTOR_MISMATCH = "CONNECTOR_MISMATCH"
    CHARGER_UNAVAILABLE = "CHARGER_UNAVAILABLE"
    POWER_LIMIT_EXCEEDED = "POWER_LIMIT_EXCEEDED"
    SITE_POWER_CAP_EXCEEDED = "SITE_POWER_CAP_EXCEEDED"


@dataclass(frozen=True, slots=True)
class StationRecommendation:
    request_id: str
    station_id: str
    rank: int
    estimated_travel_minutes: int
    estimated_wait_minutes: int
    estimated_charge_minutes: int
    estimated_finish_minute: int
    is_feasible: bool
    reason_codes: tuple[RecommendationReasonCode, ...]

    def __post_init__(self) -> None:
        _require_non_empty(self.request_id, "recommendation request_id")
        _require_non_empty(self.station_id, "recommendation station_id")
        if self.rank < 1:
            raise ValueError("recommendation rank must be at least 1")
        if any(value < 0 for value in self._estimates()):
            raise ValueError("recommendation estimates must not be negative")

    def _estimates(self) -> tuple[int, int, int, int]:
        return (
            self.estimated_travel_minutes,
            self.estimated_wait_minutes,
            self.estimated_charge_minutes,
            self.estimated_finish_minute,
        )


@dataclass(frozen=True, slots=True)
class ConstraintViolation:
    code: ConstraintViolationCode
    subject_id: str | None = None

    def __post_init__(self) -> None:
        if self.subject_id == "":
            raise ValueError("constraint violation subject_id must not be empty")


@dataclass(frozen=True, slots=True)
class ValidationResult:
    is_valid: bool
    violations: tuple[ConstraintViolation, ...]

    def __post_init__(self) -> None:
        if self.is_valid and self.violations:
            raise ValueError("valid validation results must not contain violations")
        if not self.is_valid and not self.violations:
            raise ValueError("invalid validation results must contain a violation")


@dataclass(frozen=True, slots=True)
class AcceptedPlan:
    request_id: str
    station_id: str
    charger_id: str
    start_minute: int
    end_minute: int
    allocated_power_kw: float

    def __post_init__(self) -> None:
        _require_non_empty(self.request_id, "accepted plan request_id")
        _require_non_empty(self.station_id, "accepted plan station_id")
        _require_non_empty(self.charger_id, "accepted plan charger_id")
        if self.start_minute < 0:
            raise ValueError("accepted plan start_minute must not be negative")
        if self.end_minute <= self.start_minute:
            raise ValueError("accepted plan end_minute must be after start_minute")
        if (
            isinstance(self.allocated_power_kw, bool)
            or not isinstance(self.allocated_power_kw, int | float)
            or not math.isfinite(self.allocated_power_kw)
            or self.allocated_power_kw <= 0
        ):
            raise ValueError("accepted plan allocated_power_kw must be positive")


def _require_non_empty(value: str, field_name: str) -> None:
    if not value:
        raise ValueError(f"{field_name} must not be empty")

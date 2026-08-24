"""Typed inputs and results for deterministic offline economic evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.verified_charging.network_offers.contracts import StationOffer
    from src.verified_charging.optimization.contracts import StationOptimizationInput, StationOptimizationResult


class ScheduledPowerSlice(Protocol):
    """Read-only shape shared by canonical M1 and M3 allocation slices."""

    @property
    def request_id(self) -> str: ...

    @property
    def station_id(self) -> str: ...

    @property
    def charger_id(self) -> str: ...

    @property
    def start_minute(self) -> int: ...

    @property
    def end_minute(self) -> int: ...

    @property
    def allocated_power_kw(self) -> float: ...


class EconomicInputProvenance(StrEnum):
    """Evidence class for an economic input, without implying operational truth."""

    REAL = "REAL"
    DERIVED = "DERIVED"
    CALIBRATED_SYNTHETIC = "CALIBRATED_SYNTHETIC"
    PURE_SYNTHETIC = "PURE_SYNTHETIC"


class CostComponentStatus(StrEnum):
    EVALUATED = "EVALUATED"
    UNAVAILABLE = "UNAVAILABLE"
    DISABLED = "DISABLED"


class CostUnavailableReason(StrEnum):
    TARIFF_NOT_SUPPLIED = "TARIFF_NOT_SUPPLIED"
    TARIFF_COVERAGE_GAP = "TARIFF_COVERAGE_GAP"
    DEMAND_COEFFICIENT_NOT_SUPPLIED = "DEMAND_COEFFICIENT_NOT_SUPPLIED"
    ENERGY_COST_UNAVAILABLE = "ENERGY_COST_UNAVAILABLE"


class EconomicOfferComparisonStatus(StrEnum):
    COMPARABLE = "COMPARABLE"
    UNAVAILABLE = "UNAVAILABLE"


class EconomicComparisonScope(StrEnum):
    CALLER_SUPPLIED_VERIFIED_OFFERS = "CALLER_SUPPLIED_VERIFIED_OFFERS"


class EconomicRankingStatus(StrEnum):
    APPLIED = "APPLIED"
    UNAVAILABLE = "UNAVAILABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class EconomicRankingUnavailableReason(StrEnum):
    INSUFFICIENT_ALTERNATIVES = "INSUFFICIENT_ALTERNATIVES"
    TARIFF_NOT_SUPPLIED = "TARIFF_NOT_SUPPLIED"
    TARIFF_COVERAGE_GAP = "TARIFF_COVERAGE_GAP"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    DEMAND_COEFFICIENT_NOT_SUPPLIED = "DEMAND_COEFFICIENT_NOT_SUPPLIED"
    ENERGY_COST_UNAVAILABLE = "ENERGY_COST_UNAVAILABLE"


class EconomicProofStatus(StrEnum):
    """M5-only proof state; it never changes M3 optimization statuses."""

    NOT_RUN = "NOT_RUN"
    UNPROVEN = "UNPROVEN"
    PROVEN_OPTIMAL = "PROVEN_OPTIMAL"
    INVALID_INPUT = "INVALID_INPUT"
    UNSUPPORTED_ECONOMIC_CONTEXT = "UNSUPPORTED_ECONOMIC_CONTEXT"
    RECONCILIATION_FAILED = "RECONCILIATION_FAILED"


@dataclass(frozen=True, slots=True)
class TariffWindow:
    """One absolute simulation-time price window with half-open semantics."""

    start_minute: int
    end_minute: int
    price_per_kwh: Decimal

    def __post_init__(self) -> None:
        if self.start_minute < 0 or self.end_minute <= self.start_minute:
            raise ValueError("tariff window must be a non-empty non-negative interval")
        _require_finite_decimal(self.price_per_kwh, "tariff price_per_kwh")


@dataclass(frozen=True, slots=True)
class TariffSchedule:
    """Explicit electricity procurement price signal for one currency."""

    currency: str
    windows: tuple[TariffWindow, ...]
    provenance: EconomicInputProvenance

    def __post_init__(self) -> None:
        _require_non_empty(self.currency, "tariff currency")
        if not self.windows:
            raise ValueError("tariff schedule must contain at least one window")
        ordered = sorted(self.windows, key=lambda item: (item.start_minute, item.end_minute))
        if any(left.end_minute > right.start_minute for left, right in zip(ordered, ordered[1:])):
            raise ValueError("tariff windows must not overlap")


@dataclass(frozen=True, slots=True)
class CostAwareStationOptimizationInput:
    """Explicit opt-in M5.3.2 request over one unchanged M3.1 input."""

    station_input: StationOptimizationInput
    tariff_schedule: TariffSchedule | None
    expected_currency: str

    def __post_init__(self) -> None:
        _require_non_empty(self.expected_currency, "expected currency")


@dataclass(frozen=True, slots=True)
class ObjectiveOrderCertificate:
    """Auditable admission facts for the exact-rational integer objective."""

    coefficients_by_slot: tuple[tuple[int, int, int], ...]
    common_denominator: int
    gcd_reduction: int
    reduced_coefficients_by_slot: tuple[tuple[int, int], ...]
    backend_no_scaling: bool
    zero_mip_gaps: bool


@dataclass(frozen=True, slots=True)
class CostAwareStationOptimizationResult:
    """M5 evidence plus a physically verified canonical M3.1 allocation."""

    station_result: StationOptimizationResult
    economic_proof_status: EconomicProofStatus
    economic_evaluation: OperatingCostEvaluation | None
    certificate: ObjectiveOrderCertificate | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class DemandChargeInput:
    """Caller-supplied coefficient; no real demand-charge formula is implied."""

    currency: str
    coefficient_per_peak_kw: Decimal
    provenance: EconomicInputProvenance

    def __post_init__(self) -> None:
        _require_non_empty(self.currency, "demand charge currency")
        _require_finite_decimal(self.coefficient_per_peak_kw, "demand coefficient")
        if self.coefficient_per_peak_kw < 0:
            raise ValueError("demand coefficient must not be negative")


@dataclass(frozen=True, slots=True)
class EnergyCostContribution:
    request_id: str
    station_id: str
    charger_id: str
    start_minute: int
    end_minute: int
    allocated_power_kw: Decimal
    energy_kwh: Decimal
    price_per_kwh: Decimal
    cost: Decimal


@dataclass(frozen=True, slots=True)
class EnergyCostEvaluation:
    status: CostComponentStatus
    total_energy_kwh: Decimal | None
    total_cost: Decimal | None
    currency: str | None
    provenance: EconomicInputProvenance | None
    contributions: tuple[EnergyCostContribution, ...]
    unavailable_reason: CostUnavailableReason | None


@dataclass(frozen=True, slots=True)
class PeakPowerContribution:
    site_peak_power_kw: Decimal
    coefficient_per_peak_kw: Decimal
    cost: Decimal
    currency: str
    provenance: EconomicInputProvenance


@dataclass(frozen=True, slots=True)
class PeakPowerEvaluation:
    """Actual scheduled site peak plus an optional explicit demand cost."""

    site_peak_power_kw: Decimal
    cost_status: CostComponentStatus
    contribution: PeakPowerContribution | None
    unavailable_reason: CostUnavailableReason | None


@dataclass(frozen=True, slots=True)
class OperatingCostEvaluation:
    status: CostComponentStatus
    total_cost: Decimal | None
    currency: str | None
    energy: EnergyCostEvaluation
    peak: PeakPowerEvaluation
    input_provenance: tuple[EconomicInputProvenance, ...]
    unavailable_reason: CostUnavailableReason | None


@dataclass(frozen=True, slots=True)
class EconomicComparisonContext:
    """Explicit evidence context; it never recomputes canonical M3 order."""

    currency: str
    canonical_policy: str
    scope: EconomicComparisonScope = EconomicComparisonScope.CALLER_SUPPLIED_VERIFIED_OFFERS

    def __post_init__(self) -> None:
        _require_non_empty(self.currency, "economic comparison currency")
        _require_non_empty(self.canonical_policy, "canonical policy")


@dataclass(frozen=True, slots=True)
class EconomicOfferEvidence:
    station_id: str
    canonical_rank: int
    economic_rank: int | None
    comparison_status: EconomicOfferComparisonStatus
    total_cost: Decimal | None
    currency: str | None
    evaluation: OperatingCostEvaluation | None
    input_provenance: tuple[EconomicInputProvenance, ...]
    unavailable_reason: EconomicRankingUnavailableReason | None


@dataclass(frozen=True, slots=True)
class EconomicallyRankedOffer:
    """One exact canonical offer plus M5-owned read-only economic evidence."""

    offer: StationOffer
    evidence: EconomicOfferEvidence


@dataclass(frozen=True, slots=True)
class EconomicRankingResult:
    status: EconomicRankingStatus
    ranking_applied: bool
    context: EconomicComparisonContext
    comparison_size: int
    offers: tuple[EconomicallyRankedOffer, ...]
    unavailable_reasons: tuple[EconomicRankingUnavailableReason, ...]


def _require_non_empty(value: str, field_name: str) -> None:
    if not value:
        raise ValueError(f"{field_name} must not be empty")


def _require_finite_decimal(value: Decimal, field_name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{field_name} must be a finite Decimal")

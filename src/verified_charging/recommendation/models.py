"""Models for deterministic M1.3 recommendation results."""

from dataclasses import dataclass
from enum import StrEnum

from src.verified_charging.domain import StationRecommendation
from src.verified_charging.validation import CandidatePlan


class BaselinePolicy(StrEnum):
    """The three approved M1.3 station-ranking baselines."""

    NEAREST_STATION = "NEAREST_STATION"
    LEAST_LOADED = "LEAST_LOADED"
    EARLIEST_COMPLETION = "EARLIEST_COMPLETION"


@dataclass(frozen=True, slots=True)
class RecommendationOption:
    """A ranked station recommendation and the exact feasible candidate behind it."""

    recommendation: StationRecommendation
    candidate_plan: CandidatePlan

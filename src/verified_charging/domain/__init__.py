"""Pure in-memory domain contracts for the EV charging scenarios."""

from src.verified_charging.domain.charging import (
    Charger,
    ChargerStatus,
    ConnectorType,
    EVRequest,
    NetworkState,
    Station,
)
from src.verified_charging.domain.recommendation import (
    AcceptedPlan,
    ConstraintViolation,
    ConstraintViolationCode,
    RecommendationReasonCode,
    StationRecommendation,
    ValidationResult,
)
from src.verified_charging.domain.scenario import (
    ChargerFailureEvent,
    ChargerRecoveryEvent,
    ScenarioConfig,
    ScenarioKind,
    TravelTimeMatrix,
)

__all__ = [
    "AcceptedPlan",
    "Charger",
    "ChargerFailureEvent",
    "ChargerRecoveryEvent",
    "ChargerStatus",
    "ConnectorType",
    "ConstraintViolation",
    "ConstraintViolationCode",
    "EVRequest",
    "NetworkState",
    "RecommendationReasonCode",
    "ScenarioConfig",
    "ScenarioKind",
    "Station",
    "StationRecommendation",
    "TravelTimeMatrix",
    "ValidationResult",
]

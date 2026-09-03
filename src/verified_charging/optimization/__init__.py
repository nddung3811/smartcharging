"""Deterministic, one-station optimization core for M3.1."""

from src.verified_charging.optimization.contracts import (
    CandidateRequest,
    ChargingSlice,
    FlexibleSession,
    OptimizationStatus,
    SessionAssignment,
    SessionPhase,
    StationOptimizationInput,
    StationOptimizationResult,
    VerificationStatus,
)
from src.verified_charging.optimization.station_optimizer import optimize_station

__all__ = [
    "CandidateRequest",
    "ChargingSlice",
    "FlexibleSession",
    "OptimizationStatus",
    "SessionAssignment",
    "SessionPhase",
    "StationOptimizationInput",
    "StationOptimizationResult",
    "VerificationStatus",
    "optimize_station",
]

"""Deterministic M1.2 candidate-plan validation."""

from src.validation.models import CandidatePlan
from src.validation.validator import validate_candidate_plan

__all__ = ["CandidatePlan", "validate_candidate_plan"]

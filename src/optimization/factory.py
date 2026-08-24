"""Chọn bộ xếp lịch theo cấu hình runtime.

Tách khỏi ``optimizer.py`` và ``milp_bridge.py`` để hai module đó không phải
biết tới ``settings`` — chúng vẫn dùng được trong test thuần và trong
benchmark offline mà không cần biến môi trường nào.
"""

from __future__ import annotations

from src.core.config import settings
from src.optimization.heuristic import HeuristicScheduler
from src.optimization.milp_bridge import MilpAdmissionScheduler
from src.optimization.optimizer import SchedulingAlgorithm, SmartChargingOptimizer

__all__ = ["build_scheduling_algorithm", "build_optimizer"]


def build_scheduling_algorithm() -> SchedulingAlgorithm:
    if settings.optimizer_engine == "milp":
        return MilpAdmissionScheduler(
            HeuristicScheduler(),
            time_limit_seconds=settings.optimizer_milp_time_limit_seconds,
            strict=settings.optimizer_milp_strict,
            total_budget_seconds=settings.optimizer_milp_total_budget_seconds,
            max_model_cells=settings.optimizer_milp_max_model_cells,
            horizon_cap_minutes=settings.optimizer_milp_horizon_cap_minutes,
        )
    return HeuristicScheduler()


def build_optimizer() -> SmartChargingOptimizer:
    return SmartChargingOptimizer(build_scheduling_algorithm())

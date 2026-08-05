from typing import Protocol

from src.optimization.heuristic import HeuristicScheduler
from src.optimization.models import OptimizationRequest, OptimizationResult


class SchedulingAlgorithm(Protocol):
    def optimize(self, request: OptimizationRequest) -> OptimizationResult:
        """Tạo một phương án hợp lệ hoặc raise OptimizationError."""


class SmartChargingOptimizer:
    """Interface ổn định để thay heuristic bằng LP/MILP trong tương lai."""

    def __init__(self, algorithm: SchedulingAlgorithm | None = None) -> None:
        self.algorithm = algorithm or HeuristicScheduler()

    def optimize(self, request: OptimizationRequest) -> OptimizationResult:
        return self.algorithm.optimize(request)

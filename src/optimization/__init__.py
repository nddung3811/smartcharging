"""Tầng tối ưu hoá.

Gồm hai bộ giải song song, giải hai bài toán khác nhau:

- Bộ heuristic gốc (`HeuristicScheduler`) xếp lịch cho **một** yêu cầu theo khung
  giá điện, trả về phương án rẻ nhất.
- Bộ MILP `optimize_station` (M3.1) đồng lịch **cả trạm** dưới trần công suất
  site, trả lời yêu cầu ứng viên có khả thi không và hoàn thành sớm nhất khi nào.

Hai bộ dùng contract riêng (`models` vs `contracts`) và không thay thế nhau.
"""

from src.optimization.constraints import (
    compatible_chargers,
    effective_charging_power_kw,
    electricity_price,
    remaining_grid_power_kw,
    validate_optimization_request,
    validate_optimization_result,
)
from src.optimization.energy import (
    battery_energy_kwh,
    duration_hours,
    final_soc,
    required_grid_energy_kwh,
    slot_grid_energy_kwh,
)
from src.optimization.exceptions import (
    ConstraintViolationError,
    InfeasibleScheduleError,
    InvalidOptimizationInputError,
    MissingTariffError,
    OptimizationError,
)
from src.optimization.heuristic import HeuristicScheduler
from src.optimization.models import (
    CandidateInterval,
    ChargerCandidate,
    GridLoadWindow,
    OptimizationRequest,
    OptimizationResult,
    PlannedSlot,
    StationCapacity,
    StationOccupancy,
    TariffWindow,
    TimeWindow,
)
from src.optimization.optimizer import SchedulingAlgorithm, SmartChargingOptimizer

# --- M3.1 station optimization core (nguồn: nhánh developer1) ---
from src.optimization.contracts import (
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
from src.optimization.milp_bridge import (
    MILP_METHOD,
    MilpAdmissionScheduler,
    StationAdmission,
)
from src.optimization.station_optimizer import optimize_station

__all__ = [
    "MILP_METHOD",
    "CandidateInterval",
    "CandidateRequest",
    "ChargerCandidate",
    "ChargingSlice",
    "ConstraintViolationError",
    "FlexibleSession",
    "GridLoadWindow",
    "HeuristicScheduler",
    "InfeasibleScheduleError",
    "InvalidOptimizationInputError",
    "MilpAdmissionScheduler",
    "MissingTariffError",
    "OptimizationError",
    "OptimizationRequest",
    "OptimizationResult",
    "OptimizationStatus",
    "PlannedSlot",
    "SchedulingAlgorithm",
    "SessionAssignment",
    "SessionPhase",
    "SmartChargingOptimizer",
    "StationAdmission",
    "StationCapacity",
    "StationOccupancy",
    "StationOptimizationInput",
    "StationOptimizationResult",
    "TariffWindow",
    "TimeWindow",
    "VerificationStatus",
    "battery_energy_kwh",
    "compatible_chargers",
    "duration_hours",
    "effective_charging_power_kw",
    "electricity_price",
    "final_soc",
    "optimize_station",
    "remaining_grid_power_kw",
    "required_grid_energy_kwh",
    "slot_grid_energy_kwh",
    "validate_optimization_request",
    "validate_optimization_result",
]

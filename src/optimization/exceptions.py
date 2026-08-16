class OptimizationError(Exception):
    """Base exception cho Smart Charging Optimizer."""


class InvalidOptimizationInputError(OptimizationError):
    """Đầu vào không thỏa các điều kiện cơ bản."""


class ConstraintViolationError(OptimizationError):
    """Phương án vi phạm một hard constraint."""


class InfeasibleScheduleError(OptimizationError):
    """Không thể cấp đủ năng lượng trong cửa sổ yêu cầu."""


class MissingTariffError(OptimizationError):
    """Không có biểu giá áp dụng cho một slot."""

"""Suy luận: từ trạng thái trạm hiện tại ra dự báo lúc tài xế tới nơi.

Đây là nơi mô hình gặp người dùng thật. Nguyên tắc:

* Trả về **khoảng tin cậy**, không chỉ một con số. Dự báo điểm "2,7 cổng bận"
  che mất mức độ không chắc chắn; tài xế cần biết mình đang đọc một ước lượng.
* Xác suất còn chỗ tính từ **phân bố sai số thực nghiệm** đo trên tập kiểm tra,
  không phải giả định phân phối chuẩn.
* Nói rõ khi thiếu dữ liệu. Không có lịch sử để tính xu hướng thì báo ra, chứ
  không lặng lẽ coi như xu hướng bằng không.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np

from src.forecasting.store import ForecastBundle

# Dưới ngưỡng này coi như "khó có chỗ", trên ngưỡng kia là "nhiều khả năng còn".
_LIKELY = 0.7
_RISKY = 0.4


@dataclass(frozen=True, slots=True)
class Forecast:
    """Kết quả dự báo cho một trạm tại thời điểm tài xế tới nơi."""

    capacity: int
    busy_now: int
    lead_minutes: int
    predicted_busy: float
    predicted_free: float
    busy_low: float
    busy_high: float
    probability_free: float
    trend_available: bool

    @property
    def label(self) -> str:
        """Nhãn ngắn gọn để hiển thị."""

        if self.probability_free >= _LIKELY:
            return "Nhiều khả năng còn chỗ"
        if self.probability_free >= _RISKY:
            return "Có thể phải chờ"
        return "Khả năng cao phải chờ"

    @property
    def level(self) -> str:
        """Mức rủi ro, để frontend chọn màu."""

        if self.probability_free >= _LIKELY:
            return "good"
        if self.probability_free >= _RISKY:
            return "warn"
        return "bad"


def _features(
    *,
    capacity: int,
    busy_now: int,
    busy_1h_ago: int,
    lead_minutes: int,
    at: datetime,
) -> np.ndarray:
    """Dựng vector đặc trưng, phải khớp thứ tự FEATURE_NAMES trong occupancy."""

    return np.array(
        [[
            busy_now / capacity,
            capacity - busy_now,
            (busy_now - busy_1h_ago) / capacity,
            float(lead_minutes),
            np.sin(2 * np.pi * at.hour / 24),
            np.cos(2 * np.pi * at.hour / 24),
            np.sin(2 * np.pi * at.weekday() / 7),
            np.cos(2 * np.pi * at.weekday() / 7),
            1.0 if at.weekday() >= 5 else 0.0,
            float(capacity),
        ]],
        dtype=np.float64,
    )


def forecast(
    bundle: ForecastBundle,
    *,
    capacity: int,
    busy_now: int,
    lead_minutes: int,
    at: datetime,
    busy_1h_ago: int | None = None,
) -> Forecast:
    """Dự báo số cổng bận tại thời điểm ``at + lead_minutes``.

    ``busy_1h_ago`` để tính xu hướng. Không có lịch sử thì coi như đứng yên và
    đánh dấu ``trend_available=False`` để phía hiển thị nói rõ với người dùng.
    """

    if capacity <= 0:
        raise ValueError("trạm phải có ít nhất một cổng")
    busy_now = max(0, min(busy_now, capacity))

    trend_available = busy_1h_ago is not None
    reference = busy_now if busy_1h_ago is None else max(0, min(busy_1h_ago, capacity))

    row = _features(
        capacity=capacity,
        busy_now=busy_now,
        busy_1h_ago=reference,
        lead_minutes=lead_minutes,
        at=at,
    )
    ratio = float(bundle.model.predict(row)[0])

    # Phân bố khả dĩ của tỉ lệ chiếm dụng = dự báo cộng sai số đã quan sát.
    outcomes = np.clip(ratio + bundle.residuals, 0.0, 1.0)

    # "Còn chỗ" nghĩa là số cổng bận không vượt quá capacity - 1.
    free_threshold = (capacity - 1) / capacity
    probability_free = float((outcomes <= free_threshold + 1e-9).mean())

    low, high = np.percentile(outcomes, [10, 90])
    predicted = float(np.clip(ratio, 0.0, 1.0))

    return Forecast(
        capacity=capacity,
        busy_now=busy_now,
        lead_minutes=lead_minutes,
        predicted_busy=predicted * capacity,
        predicted_free=(1.0 - predicted) * capacity,
        busy_low=float(low) * capacity,
        busy_high=float(high) * capacity,
        probability_free=probability_free,
        trend_available=trend_available,
    )

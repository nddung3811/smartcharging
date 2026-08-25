"""Đóng gói, lưu và nạp mô hình dự báo đã huấn luyện.

Bundle không chỉ chứa mô hình. Nó chứa cả **phân bố sai số trên tập kiểm tra**,
vì đó là thứ biến một con số dự đoán khô khan thành câu trả lời có ý nghĩa cho
tài xế.

Mô hình trả về "dự báo 2,7/4 cổng bận". Tài xế không cần con số đó — họ cần
biết "tới nơi có chỗ không". Muốn trả lời được thì phải biết dự báo sai lệch
cỡ nào, và điều đó chỉ đo được từ sai số thực tế trên dữ liệu chưa từng thấy.
Dùng phân bố sai số thực nghiệm thay vì giả định phân phối chuẩn: tỉ lệ chiếm
dụng bị chặn trong [0, 1] nên xấp xỉ chuẩn sẽ lệch ở hai đầu.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import joblib
import numpy as np

# Vị trí mặc định. models/ không nằm trong .gitignore nên bundle có thể commit
# nếu muốn tái lập; hiện tại để mặc định không commit vì file khá nặng.
DEFAULT_MODEL_PATH = Path("models/occupancy_vn.joblib")

BUNDLE_VERSION = 1


@dataclass(slots=True)
class ForecastBundle:
    """Mô hình cộng mọi thứ cần để diễn giải kết quả của nó."""

    model: Any
    # Sai số (thực tế trừ dự báo) trên tập kiểm tra, đơn vị tỉ lệ chiếm dụng.
    residuals: np.ndarray
    feature_names: tuple[str, ...]
    metadata: dict = field(default_factory=dict)
    version: int = BUNDLE_VERSION

    def save(self, path: Path = DEFAULT_MODEL_PATH) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)
        return path

    @classmethod
    def load(cls, path: Path = DEFAULT_MODEL_PATH) -> "ForecastBundle":
        if not path.exists():
            raise FileNotFoundError(
                f"chưa có mô hình tại {path}. Chạy:\n"
                f"  python scripts/train_occupancy_model.py "
                f"--data-dir data/vn_calibrated --from-year 2025 --to-year 2025 --pooled --save"
            )
        bundle = joblib.load(path)
        if getattr(bundle, "version", 0) != BUNDLE_VERSION:
            raise ValueError(
                f"bundle phiên bản {getattr(bundle, 'version', '?')} không khớp "
                f"phiên bản {BUNDLE_VERSION} mà mã nguồn đang chờ — huấn luyện lại"
            )
        return bundle

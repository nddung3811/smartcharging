"""Huấn luyện và đánh giá mô hình dự báo mức chiếm dụng trạm khi tới nơi.

Ba nguyên tắc đánh giá áp dụng ở đây:

1. **Chia theo trục thời gian, không chia ngẫu nhiên.** Dữ liệu chiếm dụng
   trạm tự tương quan rất mạnh: mốc 10h05 và 10h20 gần như giống nhau. Chia
   ngẫu nhiên sẽ đặt hai mốc liền kề vào hai phía train/test, mô hình chỉ cần
   nhớ là đúng, và điểm số đẹp một cách giả tạo.

2. **Luôn so với baseline ngây thơ.** Baseline là "giả định giữ nguyên": mức
   chiếm dụng lát nữa bằng mức bây giờ. Đây chính xác là thứ app VinFast đang
   làm khi hiển thị số cổng trống hiện tại. Mô hình không vượt được baseline
   này thì không đáng đưa vào sản phẩm.

3. **Báo cả sai số lẫn ý nghĩa thực tế.** Sai số 0,05 trên tỉ lệ chiếm dụng
   nghe nhỏ, nhưng với trạm 4 cổng thì đó là 0,2 cổng — cần quy đổi ra đơn vị
   người dùng hiểu được.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score

from src.forecasting.occupancy import FEATURE_NAMES

_RATIO_NOW_COLUMN = FEATURE_NAMES.index("ty_le_ban_hien_tai")
_LEAD_COLUMN = FEATURE_NAMES.index("phut_toi_noi")

# Ngưỡng coi là "trạm sắp đông": còn dưới 20% sức chứa thì tài xế nên cân nhắc
# trạm khác. Với trạm VinFast 4 cổng, đây là lúc chỉ còn chưa tới 1 cổng trống.
CONGESTION_THRESHOLD = 0.8


@dataclass(slots=True)
class Evaluation:
    """Kết quả đánh giá, đủ để trình bày mà không cần chạy lại."""

    n_train: int
    n_test: int
    capacity: int
    mae: float
    baseline_mae: float
    r2: float
    baseline_r2: float
    congestion_rate: float
    congestion_recall: float
    congestion_precision: float
    baseline_congestion_recall: float
    theo_thoi_gian_toi: dict[int, dict[str, float]] = field(default_factory=dict)

    @property
    def cai_thien_phan_tram(self) -> float:
        """Sai số giảm được bao nhiêu phần trăm so với baseline."""

        if self.baseline_mae == 0:
            return 0.0
        return (self.baseline_mae - self.mae) / self.baseline_mae * 100

    @property
    def mae_theo_cong(self) -> float:
        """Sai số quy ra số cổng, dễ hình dung hơn tỉ lệ."""

        return self.mae * self.capacity


def _baseline_predict(features: np.ndarray) -> np.ndarray:
    """Baseline: mức chiếm dụng lát nữa bằng mức bây giờ."""

    return features[:, _RATIO_NOW_COLUMN]


def _congestion_scores(
    truth: np.ndarray, predicted: np.ndarray
) -> tuple[float, float]:
    """Recall và precision cho cảnh báo "trạm sắp đông"."""

    actual = truth >= CONGESTION_THRESHOLD
    flagged = predicted >= CONGESTION_THRESHOLD
    hit = int((actual & flagged).sum())
    recall = hit / int(actual.sum()) if actual.sum() else float("nan")
    precision = hit / int(flagged.sum()) if flagged.sum() else float("nan")
    return recall, precision


def train_and_evaluate(
    features: np.ndarray,
    labels: np.ndarray,
    stamps: np.ndarray,
    capacity: int,
    test_ratio: float = 0.25,
    random_state: int = 42,
) -> tuple[HistGradientBoostingRegressor, Evaluation]:
    """Huấn luyện trên phần đầu dòng thời gian, kiểm tra trên phần đuôi."""

    order = np.argsort(stamps)
    features, labels = features[order], labels[order]

    split = int(len(features) * (1 - test_ratio))
    x_train, x_test = features[:split], features[split:]
    y_train, y_test = labels[:split], labels[split:]

    model = HistGradientBoostingRegressor(
        max_iter=400,
        learning_rate=0.06,
        max_depth=7,
        early_stopping=True,
        validation_fraction=0.15,
        random_state=random_state,
    )
    model.fit(x_train, y_train)

    predicted = model.predict(x_test)
    baseline = _baseline_predict(x_test)

    recall, precision = _congestion_scores(y_test, predicted)
    baseline_recall, _ = _congestion_scores(y_test, baseline)

    evaluation = Evaluation(
        n_train=len(x_train),
        n_test=len(x_test),
        capacity=capacity,
        mae=float(mean_absolute_error(y_test, predicted)),
        baseline_mae=float(mean_absolute_error(y_test, baseline)),
        r2=float(r2_score(y_test, predicted)),
        baseline_r2=float(r2_score(y_test, baseline)),
        congestion_rate=float((y_test >= CONGESTION_THRESHOLD).mean()),
        congestion_recall=recall,
        congestion_precision=precision,
        baseline_congestion_recall=baseline_recall,
    )

    # Tách theo thời gian lái xe: dự báo 15 phút tới dĩ nhiên dễ hơn 60 phút
    # tới, gộp chung sẽ che mất chỗ mô hình thật sự đóng góp.
    for lead in sorted({int(v) for v in x_test[:, _LEAD_COLUMN]}):
        mask = x_test[:, _LEAD_COLUMN] == lead
        if mask.sum() < 50:
            continue
        evaluation.theo_thoi_gian_toi[lead] = {
            "mae": float(mean_absolute_error(y_test[mask], predicted[mask])),
            "baseline_mae": float(mean_absolute_error(y_test[mask], baseline[mask])),
            "n": int(mask.sum()),
        }

    return model, evaluation


def format_report(evaluation: Evaluation, info: dict) -> str:
    """Bản tóm tắt đọc được, dùng thẳng khi trình bày."""

    lines = [
        f"Trạm (site ACN): {info['site']}  ·  {info['capacity']} cổng"
        f"  ·  {info['n_sessions']:,} phiên thật",
        f"Khoảng dữ liệu : {info['span'][0][:10]} → {info['span'][1][:10]}",
        f"Mẫu            : {evaluation.n_train:,} huấn luyện / {evaluation.n_test:,} kiểm tra",
        "",
        "  Dự báo mức chiếm dụng (sai số tuyệt đối trung bình):",
        f"    Baseline (giữ nguyên) : {evaluation.baseline_mae:.4f}"
        f"  ≈ {evaluation.baseline_mae * evaluation.capacity:.2f} cổng",
        f"    Mô hình               : {evaluation.mae:.4f}"
        f"  ≈ {evaluation.mae_theo_cong:.2f} cổng"
        f"   (giảm {evaluation.cai_thien_phan_tram:.1f}% sai số)",
        f"    R²  mô hình {evaluation.r2:.3f}  ·  baseline {evaluation.baseline_r2:.3f}",
        "",
        f"  Cảnh báo trạm sắp đông (≥{CONGESTION_THRESHOLD:.0%} sức chứa,"
        f" xảy ra ở {evaluation.congestion_rate * 100:.1f}% số mốc):",
        f"    Bắt được  : {evaluation.congestion_recall * 100:.1f}%"
        f"   (baseline {evaluation.baseline_congestion_recall * 100:.1f}%)",
        f"    Báo đúng  : {evaluation.congestion_precision * 100:.1f}%",
    ]
    if evaluation.theo_thoi_gian_toi:
        lines.append("")
        lines.append("  Theo thời gian lái xe tới nơi:")
        lines.append("    phút    mô hình   baseline   giảm sai số      mẫu")
        for lead, scores in sorted(evaluation.theo_thoi_gian_toi.items()):
            gain = (
                (scores["baseline_mae"] - scores["mae"]) / scores["baseline_mae"] * 100
                if scores["baseline_mae"]
                else 0.0
            )
            lines.append(
                f"    {lead:>4}    {scores['mae']:.4f}    {scores['baseline_mae']:.4f}"
                f"      {gain:+6.1f}%     {scores['n']:>7,}"
            )
    return "\n".join(lines)

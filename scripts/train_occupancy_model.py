#!/usr/bin/env python3
"""Huấn luyện mô hình dự báo còn cổng trống và in báo cáo đánh giá.

    python scripts/train_occupancy_model.py
    python scripts/train_occupancy_model.py --site jpl
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from src.forecasting.model import format_report, train_and_evaluate
from src.forecasting.occupancy import (
    FEATURE_NAMES,
    build_training_table,
    load_sessions,
)
from src.forecasting.store import DEFAULT_MODEL_PATH, ForecastBundle

# Số mẫu sai số giữ lại trong bundle, đủ để phân vị và xác suất ổn định.
_RESIDUAL_SAMPLE = 5000


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", help="chỉ chạy một trạm")
    parser.add_argument(
        "--pooled",
        action="store_true",
        help=(
            "gộp mọi trạm thành một mô hình duy nhất. Sức chứa đã là một đặc "
            "trưng nên mô hình gộp dùng được cho trạm bất kỳ, kể cả trạm chưa "
            "từng thấy — đúng thứ API cần."
        ),
    )
    parser.add_argument(
        "--save", action="store_true", help="lưu bundle để API nạp"
    )
    parser.add_argument("--data-dir", default="data/acn")
    parser.add_argument(
        "--from-year",
        type=int,
        default=2018,
        help="chỉ dùng phiên từ năm này trở đi",
    )
    parser.add_argument(
        "--to-year",
        type=int,
        default=2019,
        help=(
            "chỉ dùng phiên tới hết năm này. Mặc định 2019 vì từ 2020 COVID làm "
            "sụp nhu cầu: mức chiếm dụng đỉnh ở caltech rơi từ 79%% xuống 11%%. "
            "Huấn luyện trên giai đoạn đông rồi kiểm tra trên giai đoạn vắng là "
            "lệch phân phối, và giai đoạn vắng cũng không giống thực tế VinFast."
        ),
    )
    args = parser.parse_args()

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    sessions = load_sessions(Path(args.data_dir))
    if not sessions:
        print("Chưa có dữ liệu. Chạy scripts/fetch_acn_data.py trước.")
        return 1

    total_loaded = len(sessions)
    sessions = [
        s for s in sessions if args.from_year <= s.connected.year <= args.to_year
    ]
    if not sessions:
        print(f"Không có phiên nào trong {args.from_year}-{args.to_year}.")
        return 1

    sites = [args.site] if args.site else sorted({s.site for s in sessions})
    print(
        f"Đã nạp {total_loaded:,} phiên; dùng {len(sessions):,} phiên "
        f"trong {args.from_year}-{args.to_year} từ {len(sites)} trạm\n"
    )

    if args.pooled:
        return _run_pooled(sessions, sites, args)

    for site in sites:
        try:
            features, labels, stamps, info = build_training_table(sessions, site)
            _, evaluation = train_and_evaluate(
                features, labels, stamps, capacity=info["capacity"]
            )
        except ValueError as exc:
            print(f"── {site}: bỏ qua — {exc}\n")
            continue
        print("─" * 68)
        print(format_report(evaluation, info))
        print()
    return 0


def _run_pooled(sessions, sites, args) -> int:
    """Huấn luyện một mô hình chung cho mọi trạm, tuỳ chọn lưu ra file."""

    blocks, labels, stamps, capacities = [], [], [], {}
    for site in sites:
        try:
            x, y, t, info = build_training_table(sessions, site)
        except ValueError as exc:
            print(f"── {site}: bỏ qua — {exc}")
            continue
        blocks.append(x)
        labels.append(y)
        stamps.append(t)
        capacities[site] = info["capacity"]

    if not blocks:
        print("Không trạm nào đủ dữ liệu.")
        return 1

    features = np.vstack(blocks)
    y_all = np.concatenate(labels)
    t_all = np.concatenate(stamps)

    # Sức chứa trung bình chỉ để quy sai số ra "số cổng" cho dễ đọc; bản thân
    # mô hình đã nhận sức chứa thật của từng trạm làm một đặc trưng.
    mean_capacity = int(round(sum(capacities.values()) / len(capacities)))
    model, evaluation = train_and_evaluate(
        features, y_all, t_all, capacity=mean_capacity
    )

    info = {
        "site": f"GỘP {len(capacities)} trạm",
        "capacity": mean_capacity,
        "n_sessions": len(sessions),
        "span": (str(min(t_all))[:19], str(max(t_all))[:19]),
    }
    print("─" * 68)
    print(format_report(evaluation, info))
    print()

    if not args.save:
        print("Chưa lưu. Thêm --save để ghi bundle cho API dùng.")
        return 0

    # Sai số trên tập kiểm tra là thứ cho phép quy dự báo thành xác suất.
    order = np.argsort(t_all)
    split = int(len(features) * 0.75)
    x_test = features[order][split:]
    y_test = y_all[order][split:]
    residuals = y_test - model.predict(x_test)

    # Lấy mẫu con: bundle chỉ dùng residuals để tính phân vị và xác suất, vài
    # nghìn mẫu đã đủ ổn định. Giữ cả 69k mẫu làm file phình lên gần 2 MB mà
    # không chính xác thêm được bao nhiêu.
    if len(residuals) > _RESIDUAL_SAMPLE:
        picker = np.random.default_rng(0)
        residuals = picker.choice(residuals, _RESIDUAL_SAMPLE, replace=False)

    bundle = ForecastBundle(
        model=model,
        residuals=residuals,
        feature_names=FEATURE_NAMES,
        metadata={
            "nguon_du_lieu": args.data_dir,
            "so_tram": len(capacities),
            "suc_chua_tung_tram": capacities,
            "mae": evaluation.mae,
            "baseline_mae": evaluation.baseline_mae,
            "cai_thien_phan_tram": evaluation.cai_thien_phan_tram,
            "theo_thoi_gian_toi": evaluation.theo_thoi_gian_toi,
            "ghi_chu": (
                "Huấn luyện trên dữ liệu CALIBRATED_SYNTHETIC: hành vi nền lấy "
                "từ ACN-Data thật, hiệu chỉnh sang giờ cao điểm và mạng lưới "
                "trạm Việt Nam. Không phải số liệu VinFast thu thập."
            ),
        },
    )
    path = bundle.save(DEFAULT_MODEL_PATH)
    print(f"Đã lưu bundle: {path}  ({len(residuals):,} mẫu sai số)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

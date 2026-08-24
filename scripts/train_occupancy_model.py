#!/usr/bin/env python3
"""Huấn luyện mô hình dự báo còn cổng trống và in báo cáo đánh giá.

    python scripts/train_occupancy_model.py
    python scripts/train_occupancy_model.py --site jpl
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.forecasting.model import format_report, train_and_evaluate
from src.forecasting.occupancy import build_training_table, load_sessions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", help="chỉ chạy một trạm")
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


if __name__ == "__main__":
    raise SystemExit(main())

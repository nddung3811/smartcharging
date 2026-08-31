#!/usr/bin/env python3
"""Dựng CSV station-discovery từ registry V-Green 5.850 trạm có sẵn trong repo.

Vì sao cần: ``scripts/import_station_discovery.py`` đọc CSV theo hợp đồng cột
của bộ dữ liệu gốc ``clean_supply.csv`` (19.181 trạm) — file đó nằm ngoài repo,
trên máy người thu thập dữ liệu. Không có nó thì bảng discovery rỗng và các
trang vận hành không có gì để hiển thị.

Repo lại đã có ``data/runtime/vgreen_station_registry.jsonl``: đúng 5.850 trạm
V-Green thật, kèm toạ độ, công suất, số cổng và loại đầu nối. Script này ánh xạ
nó sang đúng hợp đồng cột của trình nạp, nên chạy được ngay mà không phải chờ
file gốc.

    python -m scripts.build_discovery_csv
    python -m scripts.build_discovery_csv --output data/runtime/discovery.csv

Khác biệt so với bộ gốc, nói rõ để không ai hiểu nhầm là dữ liệu đầy đủ:

* ``h3_r8`` để trống — trình nạp coi cột này là tuỳ chọn. Tính lại cần thư viện
  H3 và chỉ phục vụ tối ưu truy vấn theo ô lưới, không đổi nội dung trạm.
* ``vehicle_class`` để trống vì registry không ghi nhận.
* ``operator`` đặt cố định "V-Green" — toàn bộ registry là mạng lưới V-Green.
* ``current_type`` suy từ loại đầu nối: CCS2/CHADEMO là dòng một chiều, còn lại
  là xoay chiều. Đây là suy luận từ chuẩn đầu nối, không phải số liệu đo.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

DEFAULT_SOURCE = Path("data/runtime/vgreen_station_registry.jsonl")
DEFAULT_OUTPUT = Path("data/runtime/vgreen_discovery_5850.csv")

# Đúng thứ tự cột mà src/services/station_discovery_import.py mong đợi.
COLUMNS = (
    "station_id",
    "station_code",
    "name",
    "operator",
    "province_code",
    "lat",
    "lng",
    "h3_r8",
    "current_type",
    "max_power_kw",
    "num_connectors",
    "connector_types",
    "vehicle_class",
    "op_status",
)

OPERATOR = "V-Green"
# Registry chỉ liệt kê trạm đang khai thác nên mọi bản ghi vào cùng một trạng
# thái. Trình nạp lưu chuỗi này để lọc, không ép theo enum nào.
OP_STATUS = "operational"

# Đầu nối dòng một chiều; còn lại coi là xoay chiều.
_DC_CONNECTORS = {"CCS2", "CCS1", "CHADEMO", "GBT_DC"}


def _current_type(connector_types: list[str]) -> str:
    upper = {str(item).upper() for item in connector_types}
    return "DC" if upper & _DC_CONNECTORS else "AC"


def _row(record: dict) -> dict[str, str] | None:
    """Ánh xạ một bản ghi registry sang một dòng CSV, bỏ qua bản ghi thiếu."""

    station_id = str(record.get("station_id") or "").strip()
    name = str(record.get("name") or "").strip()
    latitude = record.get("latitude")
    longitude = record.get("longitude")
    if not station_id or not name or latitude is None or longitude is None:
        return None

    connectors = record.get("connector_types") or []
    if not isinstance(connectors, list):
        connectors = [connectors]

    power = record.get("charger_power_kw")
    count = record.get("charger_count")
    current = _current_type(connectors)
    # Trình nạp bắt buộc có công suất và số cổng dương khi đã khai current_type.
    # Thiếu thì bỏ trống current_type thay vì loại cả trạm khỏi bản đồ.
    if not power or not count or float(power) <= 0 or int(count) <= 0:
        current = ""

    return {
        "station_id": station_id,
        # Registry không có mã trạm riêng; dùng luôn station_id để mã là duy
        # nhất và truy ngược được về bản ghi nguồn.
        "station_code": station_id,
        "name": name,
        "operator": OPERATOR,
        "province_code": str(record.get("province_code") or "").strip(),
        "lat": str(latitude),
        "lng": str(longitude),
        "h3_r8": "",
        "current_type": current,
        "max_power_kw": "" if power is None else str(power),
        "num_connectors": "" if count is None else str(count),
        # Trình nạp dùng ast.literal_eval nên cần đúng dạng list của Python.
        "connector_types": str([str(item) for item in connectors]),
        "vehicle_class": "",
        "op_status": OP_STATUS,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    if not args.source.exists():
        print(f"Không thấy nguồn: {args.source}")
        return 1

    written = skipped = 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig để khớp csv.DictReader(utf-8-sig) phía trình nạp.
    with (
        args.source.open(encoding="utf-8") as source,
        args.output.open("w", encoding="utf-8-sig", newline="") as target,
    ):
        writer = csv.DictWriter(target, fieldnames=COLUMNS)
        writer.writeheader()
        for line in source:
            line = line.strip()
            if not line:
                continue
            try:
                row = _row(json.loads(line))
            except (json.JSONDecodeError, ValueError, TypeError):
                skipped += 1
                continue
            if row is None:
                skipped += 1
                continue
            writer.writerow(row)
            written += 1

    print(f"Đã ghi {written:,} trạm vào {args.output}")
    if skipped:
        print(f"Bỏ qua {skipped:,} bản ghi thiếu dữ liệu bắt buộc")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

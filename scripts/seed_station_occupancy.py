#!/usr/bin/env python3
"""Đặt mức chiếm dụng cổng sạc cho mạng lưới demo theo nhịp thật của Việt Nam.

Vì sao cần: dự báo còn chỗ đọc ``charger_connectors.status`` làm đầu vào chính.
Khi seed để mọi cổng ``available``, mô hình nhận cùng một đầu vào cho mọi trạm
nên trả về gần như cùng một con số — tính năng trông như đồ trang trí. Muốn
thấy nó thực sự phân biệt được trạm nào dễ kiếm chỗ, mạng lưới demo phải có
mức chiếm dụng khác nhau giữa các trạm và thay đổi theo giờ.

Đây là dữ liệu demo, đặt cạnh mạng lưới trạm cũng vốn là demo. Script KHÔNG
tạo phiên sạc giả: phiên sạc kéo theo hóa đơn, lịch sử và doanh thu, bịa ra
những thứ đó sẽ làm bẩn các màn hình khác. Chỉ đặt trạng thái cổng.

    python -m scripts.seed_station_occupancy           # đặt theo giờ hiện tại
    python -m scripts.seed_station_occupancy --hour 19 # ép giờ cao điểm tối
    python -m scripts.seed_station_occupancy --reset   # trả mọi cổng về trống

Tất định: cùng một trạm và một giờ luôn ra cùng kết quả, nên demo lặp lại được
và không "nhảy số" mỗi lần chạy.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import sys

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from src.core.database import AsyncSessionLocal
from src.core.timezone import local_now
from src.db.models.charger import Charger, ChargerConnector, ConnectorStatus
from src.db.models.station import ChargingStation

# Hệ số nhu cầu theo giờ trong ngày (giờ Việt Nam). Đỉnh chiều tối khi người
# đi làm về và ghé sạc; đáy lúc rạng sáng. Đây là hình dạng nhu cầu sạc đô thị
# quen thuộc, không phải số đo từ V-Green.
_HOUR_WEIGHT: dict[int, float] = {
    0: 0.15, 1: 0.10, 2: 0.05, 3: 0.05, 4: 0.05, 5: 0.10,
    6: 0.25, 7: 0.45, 8: 0.55, 9: 0.50, 10: 0.45, 11: 0.50,
    12: 0.55, 13: 0.45, 14: 0.40, 15: 0.45, 16: 0.60, 17: 0.80,
    18: 0.95, 19: 1.00, 20: 0.85, 21: 0.65, 22: 0.45, 23: 0.28,
}

# Mỗi trạm có một "tính cách" riêng: trạm trong trung tâm thương mại đông hơn
# trạm ven đô. Lấy tất định từ mã trạm để cùng một trạm luôn giữ đúng tính
# cách đó qua các lần chạy.
_CHARACTER_RANGE = (0.55, 1.15)


def _character(code: str) -> float:
    """Hệ số nhu cầu riêng của trạm, suy tất định từ mã trạm."""

    digest = hashlib.sha256(code.encode("utf-8")).digest()
    ratio = digest[0] / 255.0
    low, high = _CHARACTER_RANGE
    return low + ratio * (high - low)


def _busy_count(code: str, capacity: int, hour: int) -> int:
    """Số cổng đang bận của một trạm tại một giờ nhất định."""

    if capacity <= 0:
        return 0
    intensity = _HOUR_WEIGHT.get(hour, 0.5) * _character(code)
    # Nhiễu nhỏ tất định để các trạm cùng sức chứa không ra y hệt nhau.
    jitter = (hashlib.sha256(f"{code}:{hour}".encode()).digest()[0] / 255.0 - 0.5) * 0.12
    ratio = min(max(intensity + jitter, 0.0), 0.95)
    busy = round(capacity * ratio)
    # Luôn chừa ít nhất một cổng trống trừ khi thật sự kín: trạm kín đặc suốt
    # ngày làm demo bế tắc, không bấm thử được gì.
    return int(min(busy, capacity if ratio >= 0.9 else capacity - 1))


async def _run(hour: int | None, reset: bool) -> int:
    async with AsyncSessionLocal() as session:
        stations = (
            (
                await session.execute(
                    select(ChargingStation).options(
                        selectinload(ChargingStation.chargers).selectinload(
                            Charger.connectors
                        )
                    )
                )
            )
            .scalars()
            .unique()
            .all()
        )
        if not stations:
            print("Chưa có trạm nào. Chạy seed mạng lưới trước.")
            return 1

        target_hour = local_now().hour if hour is None else hour
        print(
            "Đặt mọi cổng về trống."
            if reset
            else f"Mức chiếm dụng theo giờ {target_hour:02d}:00 (giờ Việt Nam)"
        )

        for station in sorted(stations, key=lambda item: item.code):
            connectors: list[ChargerConnector] = [
                connector
                for charger in station.chargers
                for connector in charger.connectors
            ]
            capacity = len(connectors)
            if capacity == 0:
                continue

            busy = 0 if reset else _busy_count(station.code, capacity, target_hour)
            # Sắp xếp tất định để lần chạy nào cũng chọn đúng những cổng đó.
            for index, connector in enumerate(
                sorted(connectors, key=lambda item: str(item.id))
            ):
                connector.status = (
                    ConnectorStatus.OCCUPIED if index < busy else ConnectorStatus.AVAILABLE
                )

            bar = "█" * busy + "·" * (capacity - busy)
            print(f"  {station.code:<14} {busy}/{capacity} bận  {bar}  {station.name}")

        await session.commit()
    print("Xong.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--hour",
        type=int,
        choices=range(24),
        metavar="0-23",
        help="ép một giờ cụ thể thay vì giờ hiện tại (để demo giờ cao điểm)",
    )
    parser.add_argument(
        "--reset", action="store_true", help="trả mọi cổng về trạng thái trống"
    )
    args = parser.parse_args()

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    # psycopg async không chạy được trên ProactorEventLoop mặc định của Windows.
    # Trong container Linux thì không cần, nên chỉ đổi khi thật sự ở Windows.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(_run(args.hour, args.reset))


if __name__ == "__main__":
    raise SystemExit(main())

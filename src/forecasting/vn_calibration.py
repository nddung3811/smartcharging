"""Sinh dữ liệu phiên sạc hiệu chỉnh theo bối cảnh Việt Nam.

Vì sao không dùng thẳng ACN: ACN là sạc AC công sở ở Mỹ — xe cắm lì 6+ giờ,
đỉnh nhu cầu vào 8-9h sáng ngày thường. Trạm V-Green phần lớn là DC nhanh
(30-250 kW), phiên chỉ 30-60 phút, đỉnh vào buổi tối và cuối tuần. Copy thẳng
thời lượng ACN lên trạm DC là sai bản chất.

Nguyên tắc hiệu chỉnh — giữ cái chuyển được, thay cái không:

    CHUYỂN ĐƯỢC (lấy từ ACN thật):
      - Nhu cầu năng lượng mỗi phiên (kWh) — phân bố thực nghiệm
      - Hành vi nằm lì trên trụ sau khi đầy — đúng nỗi đau VinFast đang thu phí

    THAY BẰNG BỐI CẢNH VN:
      - Thời gian sạc: tính theo vật lý kWh / công suất trạm V-Green thật
      - Giờ đến: nhịp Việt Nam (đỉnh tối 17-21h, cuối tuần cao hơn)
      - Sức chứa trạm: 1-8 cổng thật từ registry V-Green

Kết quả gắn nhãn CALIBRATED_SYNTHETIC: hành vi nền là dữ liệu thật, còn thời
điểm và mạng lưới là bối cảnh Việt Nam. KHÔNG phải số liệu VinFast thu thập,
cũng không phải dữ liệu Mỹ áp bừa.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from src.forecasting.occupancy import load_sessions

# Trọng số giờ đến trong ngày, 0h-23h. Đỉnh chiều tối 17-21h, bướu trưa nhẹ,
# đêm khuya thấp. Dựa trên phản ánh người dùng và nhịp sinh hoạt đô thị VN;
# đây là giả định bối cảnh, không phải số đo — nêu rõ khi trình bày.
_HOUR_WEIGHTS = np.array([
    0.2, 0.1, 0.1, 0.1, 0.2, 0.5,   # 0-5h
    1.0, 1.6, 1.8, 1.5, 1.3, 1.4,   # 6-11h
    1.7, 1.4, 1.2, 1.3, 1.6, 2.4,   # 12-17h
    2.8, 2.7, 2.3, 1.8, 1.0, 0.5,   # 18-23h
])

# Cuối tuần nhu cầu cao hơn: người dùng cá nhân rảnh đi sạc. Thứ 2-CN.
_DAY_WEIGHTS = np.array([1.0, 1.0, 1.0, 1.0, 1.1, 1.4, 1.35])

# Bộ trạm đại diện, phủ dải sức chứa và công suất thật của V-Green.
# Mỗi trạm sinh riêng để mô hình học được cả trạm nhỏ dễ đầy lẫn trạm lớn.
_STATION_PROFILES = (
    # (mã, số cổng, kW/cổng, phiên/cổng/ngày, trần nằm-lì phút)
    # Trần nằm-lì: VinFast thu 1.000 đ/phút sau 10 phút miễn phí, nên tài xế
    # rời sớm hơn hẳn công sở Mỹ. Trạm DC nhanh trần thấp; chung cư sạc qua
    # đêm nên để dài. Đây là hiệu chỉnh theo chính sách phí thật của V-Green.
    # phiên/cổng/ngày cao vì phiên DC ngắn (~35 phút) — đông là do LƯU LƯỢNG,
    # đúng thực tế VinFast giờ cao điểm với đội Xanh SM, không phải phiên dài.
    ("vn_dc60_small", 2, 60.0, 13.0, 25.0),
    ("vn_dc60_mid", 4, 60.0, 12.0, 25.0),
    ("vn_dc30_lot", 6, 30.0, 10.0, 30.0),
    ("vn_dc120_hub", 4, 120.0, 14.0, 20.0),
    ("vn_dc250_highway", 3, 250.0, 17.0, 15.0),
    ("vn_ac11_resident", 8, 11.0, 2.8, 240.0),
)

_EFFICIENCY = 0.9
_START = datetime(2025, 1, 1, tzinfo=timezone.utc)
_DAYS = 120
_HTTP_FORMAT = "%a, %d %b %Y %H:%M:%S GMT"


@dataclass(frozen=True, slots=True)
class BehaviorPool:
    """Kho hành vi thật rút từ ACN để lấy mẫu lại."""

    kwh: np.ndarray
    idle_minutes: np.ndarray

    @classmethod
    def from_acn(cls, data_dir: Path, max_year: int = 2019) -> "BehaviorPool":
        # Chỉ lấy trước COVID: giai đoạn có nhu cầu và tranh chấp thật.
        sessions = [
            s for s in load_sessions(data_dir) if s.connected.year <= max_year
        ]
        kwh = np.array([s.kwh for s in sessions if s.kwh > 0])
        idle = np.array([s.idle_minutes for s in sessions])
        return cls(kwh=kwh, idle_minutes=idle)


def _emit_station(
    profile: tuple[str, int, float, float],
    pool: BehaviorPool,
    rng: np.random.Generator,
) -> list[dict]:
    code, ports, power_kw, per_port_day, idle_cap = profile
    target_sessions = int(ports * per_port_day * _DAYS)

    sessions: list[dict] = []
    for _ in range(target_sessions):
        day = int(rng.integers(0, _DAYS))
        weekday = (_START + timedelta(days=day)).weekday()
        # Chọn giờ theo trọng số ngày-trong-tuần nhân giờ-trong-ngày.
        hour = int(rng.choice(24, p=_HOUR_WEIGHTS / _HOUR_WEIGHTS.sum()))
        # Nhịp cuối tuần: bỏ qua nếu ngày đó bị nhịp tuần loại ngẫu nhiên.
        if rng.random() > _DAY_WEIGHTS[weekday] / _DAY_WEIGHTS.max():
            continue
        minute = int(rng.integers(0, 60))
        arrival = _START + timedelta(days=day, hours=hour, minutes=minute)

        # Nhu cầu năng lượng: lấy mẫu thật từ ACN.
        kwh = float(rng.choice(pool.kwh))
        # Thời gian sạc: vật lý, theo công suất trạm VN thật.
        charge_minutes = kwh / (power_kw * _EFFICIENCY) * 60
        # Nằm lì sau khi đầy: lấy mẫu thật từ ACN nhưng cắt trần theo áp lực
        # phí giữ trụ VN. Giữ đúng dạng phân bố (nhiều người rời ngay, số ít
        # nán lại) mà không mang theo thói cắm-cả-ngày của công sở Mỹ.
        idle_minutes = min(float(rng.choice(pool.idle_minutes)), idle_cap)

        done = arrival + timedelta(minutes=charge_minutes)
        disconnect = done + timedelta(minutes=idle_minutes)

        sessions.append(
            {
                "sessionID": f"{code}_{arrival:%Y%m%d%H%M}_{rng.integers(1e6)}",
                "stationID": f"{code}-p{rng.integers(1, ports + 1)}",
                "connectionTime": arrival.strftime(_HTTP_FORMAT),
                "doneChargingTime": done.strftime(_HTTP_FORMAT),
                "disconnectTime": disconnect.strftime(_HTTP_FORMAT),
                "kWhDelivered": round(kwh, 3),
                "provenance": "CALIBRATED_SYNTHETIC",
            }
        )
    return sessions


def generate(
    acn_dir: Path = Path("data/acn"),
    out_dir: Path = Path("data/vn_calibrated"),
    seed: int = 20260101,
) -> dict[str, int]:
    """Sinh phiên sạc kiểu VN cho từng trạm đại diện, ghi ra JSONL."""

    pool = BehaviorPool.from_acn(acn_dir)
    if len(pool.kwh) == 0:
        raise ValueError("chưa có dữ liệu ACN — chạy scripts/fetch_acn_data.py trước")

    rng = np.random.default_rng(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}

    for profile in _STATION_PROFILES:
        code = profile[0]
        sessions = _emit_station(profile, pool, rng)
        path = out_dir / f"{code}_sessions.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for session in sessions:
                handle.write(json.dumps(session, ensure_ascii=False) + "\n")
        counts[code] = len(sessions)

    return counts

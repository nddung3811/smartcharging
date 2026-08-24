"""Dựng chuỗi thời gian chiếm dụng trạm từ dữ liệu phiên sạc thật ACN-Data.

Ánh xạ khái niệm sang bài toán VinFast:

    site ACN (bãi xe nhiều trụ)  <->  trạm sạc VinFast
    stationID ACN (một trụ)      <->  cổng sạc

Câu hỏi cần trả lời không phải "trạm còn mấy cổng trống lúc này" — app VinFast
đã hiển thị được — mà là "sau T phút nữa khi tôi lái tới nơi thì còn chỗ
không". Đó là hai câu khác nhau, và câu thứ hai chỉ trả lời được bằng dự báo.

Module này lo phần dữ liệu: đọc phiên sạc, dựng lưới thời gian đều, đếm số
cổng bận tại mỗi mốc, rồi sinh mẫu huấn luyện dạng
``(trạng thái lúc t, thời gian tới nơi Δ) -> còn chỗ tại t+Δ?``
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

# Định dạng thời gian ACN trả về, ví dụ "Wed, 25 Apr 2018 11:08:04 GMT".
_HTTP_FORMAT = "%a, %d %b %Y %H:%M:%S %Z"

# Lưới 15 phút: đủ mịn để bắt được biến động khi xe đến/đi, đủ thô để 66.745
# phiên không nở thành bảng khổng lồ.
SLOT_MINUTES = 15


@dataclass(frozen=True, slots=True)
class Session:
    """Một phiên sạc thật, đã chuẩn hoá."""

    site: str
    station_id: str
    connected: datetime
    disconnected: datetime
    done_charging: datetime | None
    kwh: float

    @property
    def duration_minutes(self) -> float:
        return (self.disconnected - self.connected).total_seconds() / 60

    @property
    def idle_minutes(self) -> float:
        """Thời gian nằm lì trên trụ sau khi pin đã đầy.

        Đây là biến số then chốt: nó là nguyên nhân trực tiếp khiến trụ bị
        chiếm chỗ, và là thứ VinFast thu 1.000 đ/phút để hạn chế.
        """

        if self.done_charging is None:
            return 0.0
        gap = (self.disconnected - self.done_charging).total_seconds() / 60
        return max(0.0, gap)


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.strptime(value, _HTTP_FORMAT)


def load_sessions(data_dir: Path = Path("data/acn")) -> list[Session]:
    """Đọc toàn bộ phiên sạc từ các file JSONL đã tải về."""

    sessions: list[Session] = []
    for path in sorted(data_dir.glob("*_sessions.jsonl")):
        site = path.stem.replace("_sessions", "")
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            connected = _parse(row.get("connectionTime"))
            disconnected = _parse(row.get("disconnectTime"))
            # Phiên thiếu mốc đầu/cuối hoặc có thời lượng âm không dựng được
            # khoảng chiếm dụng, bỏ qua thay vì đoán.
            if connected is None or disconnected is None or disconnected <= connected:
                continue
            sessions.append(
                Session(
                    site=site,
                    station_id=str(row.get("stationID") or "?"),
                    connected=connected,
                    disconnected=disconnected,
                    done_charging=_parse(row.get("doneChargingTime")),
                    kwh=float(row.get("kWhDelivered") or 0.0),
                )
            )
    return sessions


def site_capacity(sessions: list[Session], site: str) -> int:
    """Số cổng của một trạm, suy ra từ số trụ từng xuất hiện trong dữ liệu.

    ACN không công bố sức chứa danh nghĩa. Đếm số trụ riêng biệt là ước lượng
    sát nhất, và cũng đúng với cách người dùng cảm nhận: trụ nào chưa từng
    thấy ai dùng thì coi như không tồn tại.
    """

    return len({s.station_id for s in sessions if s.site == site})


def occupancy_series(
    sessions: list[Session], site: str, slot_minutes: int = SLOT_MINUTES
) -> tuple[np.ndarray, np.ndarray]:
    """Đếm số cổng bận tại từng mốc thời gian của một trạm.

    Trả về ``(mốc thời gian, số cổng bận)``. Dùng cộng dồn hiệu (difference
    array) thay vì quét từng phiên trên từng mốc: 66.745 phiên nhân vài trăm
    nghìn mốc là phép tính không cần thiết.
    """

    site_sessions = [s for s in sessions if s.site == site]
    if not site_sessions:
        return np.array([]), np.array([])

    start = min(s.connected for s in site_sessions)
    end = max(s.disconnected for s in site_sessions)
    step = timedelta(minutes=slot_minutes)
    slots = int((end - start) / step) + 1

    delta = np.zeros(slots + 1, dtype=np.int32)
    for session in site_sessions:
        begin = int((session.connected - start) / step)
        finish = int((session.disconnected - start) / step)
        begin = max(0, min(begin, slots))
        finish = max(0, min(finish, slots))
        delta[begin] += 1
        delta[finish + 1 if finish + 1 <= slots else slots] -= 1

    busy = np.cumsum(delta[:-1])
    times = np.array([start + i * step for i in range(slots)])
    return times, busy


def build_training_table(
    sessions: list[Session],
    site: str,
    lead_minutes: tuple[int, ...] = (15, 30, 45, 60),
    slot_minutes: int = SLOT_MINUTES,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """Sinh mẫu huấn luyện cho câu hỏi "tới nơi sau Δ phút thì trạm đông cỡ nào".

    Nhãn là **tỉ lệ chiếm dụng** tại t+Δ, không phải nhãn nhị phân còn/hết chỗ.
    Lý do: các site ACN có sức chứa lớn hơn nhu cầu nhiều (JPL 52 cổng), nên
    "còn ít nhất một cổng trống" đúng ở 100% số mốc — không có gì để học. Tỉ lệ
    chiếm dụng thì luôn có tín hiệu, và từ nó suy ra được xác suất còn chỗ cho
    trạm bất kỳ sức chứa nào, kể cả trạm VinFast chỉ có 2-8 cổng.

    Trả về ``(X, y, thời điểm t, thông tin phụ)``. Thời điểm t được trả kèm để
    chia train/test theo trục thời gian — chia ngẫu nhiên sẽ khiến mô hình
    nhìn thấy tương lai và cho điểm số ảo.
    """

    times, busy = occupancy_series(sessions, site, slot_minutes)
    if len(times) == 0:
        raise ValueError(f"không có dữ liệu cho site {site}")

    capacity = site_capacity(sessions, site)
    if capacity == 0:
        raise ValueError(f"site {site} không có trụ nào")

    steps_per_hour = 60 // slot_minutes
    leads = [lead // slot_minutes for lead in lead_minutes]
    max_lead = max(leads)
    # Cần một giờ lịch sử phía trước để tính xu hướng.
    first = steps_per_hour

    rows: list[list[float]] = []
    labels: list[float] = []
    stamps: list[datetime] = []

    for index in range(first, len(times) - max_lead):
        now = times[index]
        current = int(busy[index])
        hour_ago = int(busy[index - steps_per_hour])
        free_now = capacity - current

        for lead_min, lead_steps in zip(lead_minutes, leads, strict=True):
            future = int(busy[index + lead_steps])
            rows.append(
                [
                    # Trạng thái hiện tại — thứ app đang hiển thị
                    current / capacity,
                    free_now,
                    # Xu hướng một giờ qua: đang đầy dần hay vãn dần
                    (current - hour_ago) / capacity,
                    # Thời gian lái xe tới nơi
                    lead_min,
                    # Nhịp tuần: mã hoá vòng tròn để 23h và 0h nằm cạnh nhau
                    np.sin(2 * np.pi * now.hour / 24),
                    np.cos(2 * np.pi * now.hour / 24),
                    np.sin(2 * np.pi * now.weekday() / 7),
                    np.cos(2 * np.pi * now.weekday() / 7),
                    1.0 if now.weekday() >= 5 else 0.0,
                    capacity,
                ]
            )
            labels.append(future / capacity)
            stamps.append(now)

    info = {
        "site": site,
        "capacity": capacity,
        "slot_minutes": slot_minutes,
        "lead_minutes": list(lead_minutes),
        "n_sessions": sum(1 for s in sessions if s.site == site),
        "span": (times[0].isoformat(), times[-1].isoformat()),
    }
    return np.array(rows, dtype=np.float64), np.array(labels), np.array(stamps), info


FEATURE_NAMES = (
    "ty_le_ban_hien_tai",
    "so_cong_trong_hien_tai",
    "xu_huong_1_gio",
    "phut_toi_noi",
    "gio_sin",
    "gio_cos",
    "thu_sin",
    "thu_cos",
    "cuoi_tuan",
    "suc_chua",
)

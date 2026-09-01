"""Lựa chọn của tài xế phải đi tới được bộ giải.

Bộ giải biết tối ưu theo giá, nhưng chỉ khi có ai đó truyền bảng giá và chế độ
ưu tiên xuống. Mối nối đó nằm rải ở ba chỗ và không có test thì rất dễ đứt lặng
lẽ: mọi thứ vẫn chạy, vẫn trả về lịch sạc, chỉ là tài xế lặng lẽ trả giá cao
điểm mãi mãi.
"""

from __future__ import annotations

from types import SimpleNamespace

from src.integrations.economics import (
    NORMAL_RATE,
    OFF_PEAK_RATE,
    PEAK_RATE,
    energy_price_series,
)
from src.services.verified_decision import _priority_for
from src.verified_charging.optimization.contracts import ChargingPriority


def _request(*, charge_immediately: bool) -> SimpleNamespace:
    return SimpleNamespace(charge_immediately=charge_immediately)


def test_sac_ngay_thi_uu_tien_thoi_gian() -> None:
    assert _priority_for(_request(charge_immediately=True)) is ChargingPriority.TIME


def test_hen_gio_lay_xe_thi_uu_tien_chi_phi() -> None:
    """Đã cho giờ lấy xe nghĩa là có thời gian dư, và thời gian dư đổi được ra tiền."""

    assert _priority_for(_request(charge_immediately=False)) is ChargingPriority.COST


def test_day_gia_phu_het_khoang_duoc_hoi() -> None:
    series = energy_price_series(0, 1440)

    assert series
    assert series[0][0] == 0, "phải có giá ngay từ phút đầu, nếu không bộ giải bỏ qua chi phí"


def test_day_gia_chi_ghi_diem_doi_gia() -> None:
    """Ghi từng phút thì mô hình phình vô ích; giá giữ nguyên tới mốc kế tiếp."""

    series = energy_price_series(0, 1440)
    prices = [price for _, price in series]

    assert len(series) < 24, "một ngày chỉ có vài lần đổi giá"
    assert all(prices[index] != prices[index + 1] for index in range(len(prices) - 1))


def test_day_gia_dung_ba_bac_evn() -> None:
    """Bộ giải phải tối ưu theo đúng bảng giá dùng để tính tiền cho tài xế."""

    prices = {price for _, price in energy_price_series(0, 1440)}

    assert prices <= {float(OFF_PEAK_RATE), float(NORMAL_RATE), float(PEAK_RATE)}


def test_khoang_rong_khong_sinh_gia() -> None:
    assert energy_price_series(100, 100) == ()
    assert energy_price_series(100, 50) == ()

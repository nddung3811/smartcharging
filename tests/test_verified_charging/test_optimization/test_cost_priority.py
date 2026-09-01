"""Xếp lịch sạc theo giá điện, không chỉ theo thời gian.

Trước đây bộ giải chỉ có mục tiêu thời gian, nên xe luôn được sạc sớm nhất có
thể — trúng khung giờ cao điểm cũng chấp nhận. Giá cao điểm gấp hơn ba lần thấp
điểm, nên với một lần sạc đầy khoản chênh là đáng kể.

Các test dưới đây khoá hai điều: chọn ưu tiên chi phí thì thật sự rẻ hơn, và
hạn hoàn thành vẫn được tôn trọng tuyệt đối ở cả hai chế độ.
"""

from __future__ import annotations

import pytest

from src.verified_charging.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.verified_charging.optimization import (
    CandidateRequest,
    OptimizationStatus,
    StationOptimizationInput,
    optimize_station,
)
from src.verified_charging.optimization.contracts import ChargingPriority
from src.verified_charging.optimization.time_grid import canonical_breakpoints

# Giá EVN dùng trong src/integrations/economics.py, rút gọn về hai mức để test
# đọc được: nửa đầu khung giờ đắt, nửa sau rẻ.
PEAK_PRICE = 5025.0
OFF_PEAK_PRICE = 1609.0
PRICE_DROP_MINUTE = 60

# Bảng giá dạng (phút bắt đầu, giá): đắt từ phút 0, rẻ từ phút 60.
PRICES = ((0, PEAK_PRICE), (PRICE_DROP_MINUTE, OFF_PEAK_PRICE))


def _station() -> Station:
    return Station("station-a", 100.0, [Charger("c1", ConnectorType.CCS2, 60.0, ChargerStatus.AVAILABLE)])


def _candidate(energy: float = 10.0, deadline: int = 120) -> CandidateRequest:
    # Hạn 120 phút cho một lượng điện chỉ cần 10 phút sạc: dư thời gian để chờ
    # khung giờ rẻ, đúng tình huống cắm xe qua đêm.
    return CandidateRequest("candidate", "station-a", ConnectorType.CCS2, 0, deadline, energy, 60.0)


def _energy_cost(result, prices=PRICES) -> float:
    """Tiền điện thực tế của phương án, tính lại từ các lát sạc đã xếp."""

    def price_at(minute: int) -> float:
        applicable = 0.0
        for boundary, price in prices:
            if boundary <= minute:
                applicable = price
        return applicable

    return sum(
        item.allocated_power_kw * (item.end_minute - item.start_minute) / 60 * price_at(item.start_minute)
        for item in result.charging_slices
    )


def test_moc_doi_gia_tro_thanh_diem_cat_thoi_gian() -> None:
    """Thiếu điểm cắt tại mốc đổi giá thì một đoạn vắt qua hai mức giá.

    Khi đó phần điện dùng ở khung đắt bị tính theo giá rẻ — sai theo hướng có
    lợi cho báo cáo và bất lợi cho người trả tiền.
    """

    input_value = StationOptimizationInput(
        0, 120, 15, _station(), (), _candidate(), energy_price_per_kwh_by_minute=PRICES
    )

    assert PRICE_DROP_MINUTE in canonical_breakpoints(input_value)


def test_uu_tien_chi_phi_re_hon_uu_tien_thoi_gian() -> None:
    fastest = optimize_station(
        StationOptimizationInput(
            0, 120, 15, _station(), (), _candidate(), energy_price_per_kwh_by_minute=PRICES
        )
    )
    cheapest = optimize_station(
        StationOptimizationInput(
            0,
            120,
            15,
            _station(),
            (),
            _candidate(),
            priority=ChargingPriority.COST,
            energy_price_per_kwh_by_minute=PRICES,
        )
    )

    assert fastest.candidate_served is True
    assert cheapest.candidate_served is True
    assert _energy_cost(cheapest) < _energy_cost(fastest)


def test_uu_tien_chi_phi_dung_khung_gio_re() -> None:
    result = optimize_station(
        StationOptimizationInput(
            0,
            120,
            15,
            _station(),
            (),
            _candidate(),
            priority=ChargingPriority.COST,
            energy_price_per_kwh_by_minute=PRICES,
        )
    )

    charged_in_peak = sum(
        item.allocated_power_kw * (item.end_minute - item.start_minute) / 60
        for item in result.charging_slices
        if item.start_minute < PRICE_DROP_MINUTE
    )

    # Đủ thời gian để chờ hết khung đắt, nên không nên có điện nào mua giá cao.
    assert charged_in_peak == pytest.approx(0.0, abs=1e-6)


def test_han_hoan_thanh_van_duoc_ton_trong_khi_uu_tien_chi_phi() -> None:
    """Rẻ đến mấy cũng không được giao xe muộn hơn lúc tài xế cần."""

    # Hạn 30 phút: nằm trọn trong khung giá đắt, không có đường nào né.
    result = optimize_station(
        StationOptimizationInput(
            0,
            120,
            15,
            _station(),
            (),
            _candidate(deadline=30),
            priority=ChargingPriority.COST,
            energy_price_per_kwh_by_minute=PRICES,
        )
    )

    assert result.candidate_served is True
    assert result.candidate_completion_minute is not None
    assert result.candidate_completion_minute <= 30


def test_khong_co_bang_gia_thi_giu_nguyen_hanh_vi_cu() -> None:
    """Không có giá thì không tối ưu theo giá — thà bỏ qua còn hơn bịa số."""

    without_prices = optimize_station(StationOptimizationInput(0, 120, 15, _station(), (), _candidate()))

    assert without_prices.status is OptimizationStatus.OPTIMAL
    assert without_prices.candidate_served is True


def test_uu_tien_chi_phi_bat_buoc_phai_co_bang_gia() -> None:
    with pytest.raises(ValueError, match="cost priority requires an energy price series"):
        StationOptimizationInput(0, 120, 15, _station(), (), _candidate(), priority=ChargingPriority.COST)


def test_gia_am_bi_tu_choi() -> None:
    with pytest.raises(ValueError, match="energy price must not be negative"):
        StationOptimizationInput(
            0, 120, 15, _station(), (), _candidate(), energy_price_per_kwh_by_minute=((0, -1.0),)
        )

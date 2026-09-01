"""Bộ giải phục vụ tài xế xếp lịch theo giá điện, không chỉ theo thời gian.

Đây là bộ giải nằm trên đường đi thật của một yêu cầu sạc. Trước đây sáu mục
tiêu của nó đều về thời gian và độ ổn định — khả thi, nhận xe, xe này xong sớm,
xe khác xong sớm, ít đổi trụ, ít xáo trộn — không mục tiêu nào là tiền. Xe vì
thế luôn được xếp sạc sớm nhất có thể, mà sớm nhất trong ngày thường rơi đúng
khung giờ cao điểm.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from src.verified_charging.domain.charging import Charger, ConnectorType, Station
from src.verified_charging.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    NetworkPolicy,
    OfferStatus,
)
from src.verified_charging.network_offers.station_evaluator import evaluate_station
from src.verified_charging.optimization.contracts import ChargingPriority
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    StationRuntimeState,
)

# Giá EVN dùng trong src/integrations/economics.py, rút gọn còn hai mức để test
# đọc được: đắt nửa đầu khung giờ, rẻ nửa sau.
PEAK_PRICE = 5025.0
OFF_PEAK_PRICE = 1609.0
PRICE_DROP_MINUTE = 60
PRICES = ((0, PEAK_PRICE), (PRICE_DROP_MINUTE, OFF_PEAK_PRICE))

HORIZON_MINUTES = 180


def _state() -> StationRuntimeState:
    return StationRuntimeState(
        0,
        Station("s", 100.0, [Charger("c1", ConnectorType.CCS2, 60.0)]),
        (),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, HORIZON_MINUTES),
    )


def _request(**changes: object) -> InitialNetworkRequest:
    request = InitialNetworkRequest(
        "candidate",
        0,
        "origin",
        ConnectorType.CCS2,
        # Cần 5 kWh, trụ 50 kW: chỉ mất 6 phút sạc nhưng có tới 150 phút hạn.
        # Dư thời gian để chờ khung rẻ — đúng tình huống cắm xe qua đêm.
        5.0,
        50.0,
        150,
        None,
        None,
        NetworkPolicy.EARLIEST_COMPLETION,
        (),
        30.0,
    )
    return replace(request, **changes)


def _energy_cost(offer) -> float:
    """Tiền điện thực tế của lời chào, tính lại từ các lát sạc đã xếp."""

    def price_at(minute: int) -> float:
        applicable = 0.0
        for boundary, price in PRICES:
            if boundary <= minute:
                applicable = price
        return applicable

    return sum(
        item.allocated_power_kw * (item.end_minute - item.start_minute) / 60 * price_at(item.start_minute)
        for item in offer.candidate_charging_slices
    )


def test_uu_tien_chi_phi_re_hon_uu_tien_thoi_gian() -> None:
    eligible = EligibleStation(_state(), 0, 0)

    fastest = evaluate_station(eligible, _request(energy_price_per_kwh_by_minute=PRICES))
    cheapest = evaluate_station(
        EligibleStation(_state(), 0, 0),
        _request(energy_price_per_kwh_by_minute=PRICES, priority=ChargingPriority.COST),
    )

    assert fastest.status is OfferStatus.VERIFIED_FEASIBLE
    assert cheapest.status is OfferStatus.VERIFIED_FEASIBLE
    assert _energy_cost(cheapest) < _energy_cost(fastest)


def test_uu_tien_chi_phi_ne_khung_gio_dat() -> None:
    offer = evaluate_station(
        EligibleStation(_state(), 0, 0),
        _request(energy_price_per_kwh_by_minute=PRICES, priority=ChargingPriority.COST),
    )

    charged_in_peak = sum(
        item.allocated_power_kw * (item.end_minute - item.start_minute) / 60
        for item in offer.candidate_charging_slices
        if item.start_minute < PRICE_DROP_MINUTE
    )

    assert charged_in_peak == pytest.approx(0.0, abs=1e-6)


def test_han_hoan_thanh_van_duoc_ton_trong_khi_uu_tien_chi_phi() -> None:
    """Rẻ đến mấy cũng không được giao xe muộn hơn lúc tài xế cần."""

    # Hạn 30 phút nằm trọn trong khung đắt: không có đường nào né được.
    offer = evaluate_station(
        EligibleStation(_state(), 0, 0),
        _request(
            energy_deadline_minute=30,
            energy_price_per_kwh_by_minute=PRICES,
            priority=ChargingPriority.COST,
        ),
    )

    assert offer.status is OfferStatus.VERIFIED_FEASIBLE
    assert offer.completion_minute is not None
    assert offer.completion_minute <= 30


def test_khong_co_bang_gia_thi_giu_nguyen_hanh_vi_cu() -> None:
    """Không có bảng giá thì không tối ưu theo giá, thay vì bịa ra một con số."""

    offer = evaluate_station(EligibleStation(_state(), 0, 0), _request())

    assert offer.status is OfferStatus.VERIFIED_FEASIBLE
    assert offer.completion_minute is not None

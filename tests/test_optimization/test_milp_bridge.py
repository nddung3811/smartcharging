"""Kiểm tra cầu nối MILP: lọc trạm theo trần công suất rồi để heuristic xếp giờ.

Các test dùng thông số VinFast thật (VF 8 Standard, trụ DC 60 kW) để tình
huống sát với mạng lưới đang vận hành.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from src.optimization.exceptions import InfeasibleScheduleError
from src.optimization.heuristic import HeuristicScheduler
from src.optimization.milp_bridge import (
    MILP_METHOD,
    MilpAdmissionScheduler,
    build_station_input,
    evaluate_station,
)
from src.optimization.models import (
    ChargerCandidate,
    OptimizationRequest,
    StationCapacity,
    StationOccupancy,
)
from src.optimization.tariffs import business_tariff_windows

START = datetime(2026, 8, 24, 1, 0, tzinfo=timezone.utc)
# Hạn chót 2 giờ nằm gọn trong trần chân trời mặc định (120 phút), nên các
# test dưới đây suy luận trên mô hình phủ TRỌN hạn chót. Trường hợp hạn chót
# dài hơn trần được kiểm riêng ở nhóm "chân trời bị cắt ngắn".
DEPARTURE = START + timedelta(hours=2)
FAR_DEPARTURE = START + timedelta(hours=24)

STATION_A = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
STATION_B = uuid.UUID("00000000-0000-4000-8000-0000000000b1")


def _connector(
    station_id: uuid.UUID,
    *,
    connector_type: str = "ccs2",
    max_power_kw: str = "60",
) -> ChargerCandidate:
    connector_id = uuid.uuid4()
    return ChargerCandidate(
        id=connector_id,
        charger_id=uuid.uuid4(),
        station_id=station_id,
        max_power_kw=Decimal(max_power_kw),
        connector_type=connector_type,
        station_power_limit_kw=Decimal(max_power_kw),
        charger_power_limit_kw=Decimal(max_power_kw),
    )


def _request(
    *,
    chargers: tuple[ChargerCandidate, ...],
    capacities: tuple[StationCapacity, ...] = (),
    occupancy: tuple[StationOccupancy, ...] = (),
    departure: datetime = DEPARTURE,
) -> OptimizationRequest:
    # VF 8 Standard: pin 87.70 kWh, DC tối đa 150 kW.
    return OptimizationRequest(
        request_id=uuid.uuid4(),
        battery_capacity_kwh=Decimal("87.70"),
        current_soc=Decimal("20"),
        target_soc=Decimal("80"),
        charging_efficiency=Decimal("0.9"),
        vehicle_max_power_kw=Decimal("150"),
        earliest_start_time=START,
        departure_time=departure,
        site_power_limit_kw=Decimal("60"),
        required_connector_types=frozenset({"ccs2"}),
        chargers=chargers,
        tariff_windows=business_tariff_windows(START, departure),
        station_capacities=capacities,
        station_occupancy=occupancy,
    )


def _occupancy(
    connector: ChargerCandidate,
    *,
    energy_kwh: str,
    power_kw: str,
    charging_now: bool = True,
) -> StationOccupancy:
    return StationOccupancy(
        request_id=uuid.uuid4(),
        station_id=connector.station_id,
        charger_id=connector.charger_id,
        connector_id=connector.id,
        connector_type=connector.connector_type,
        start=START,
        end=DEPARTURE,
        remaining_energy_kwh=Decimal(energy_kwh),
        max_power_kw=Decimal(power_kw),
        is_charging_now=charging_now,
    )


# --- build_station_input: khi nào từ chối kết luận -------------------------


def test_build_station_input_none_without_capacity():
    request = _request(chargers=(_connector(STATION_A),))
    assert build_station_input(request, STATION_A) is None


def test_build_station_input_none_for_ac_only_station():
    # type_2 không có trong từ vựng ConnectorType của M1 nên không mô hình hoá
    # được; phải trả None chứ không được coi là không khả thi.
    connector = _connector(STATION_A, connector_type="type_2", max_power_kw="11")
    request = _request(
        chargers=(connector,),
        capacities=(StationCapacity(STATION_A, Decimal("60")),),
    )
    assert build_station_input(request, STATION_A) is None


def test_ac_only_station_is_not_rejected():
    connector = _connector(STATION_A, connector_type="type_2", max_power_kw="11")
    request = _request(
        chargers=(connector,),
        capacities=(StationCapacity(STATION_A, Decimal("60")),),
    )
    admission = evaluate_station(request, STATION_A, time_limit_seconds=5.0)
    assert admission.admitted is True
    assert admission.proven_infeasible is False


def test_build_station_input_uses_valid_slot_grid():
    request = _request(
        chargers=(_connector(STATION_A),),
        capacities=(StationCapacity(STATION_A, Decimal("60")),),
    )
    station_input = build_station_input(request, STATION_A)
    assert station_input is not None
    # slot_minutes mặc định của sản phẩm là 30, MILP chỉ nhận 5/10/15.
    assert station_input.slot_minutes == 15
    # Hạn chót 2 giờ nằm trong trần nên chân trời giữ nguyên 120 phút.
    assert station_input.horizon_end_minute == 120
    assert station_input.station.site_power_cap_kw == pytest.approx(60.0)


def test_reserved_power_reduces_site_cap():
    request = _request(
        chargers=(_connector(STATION_A),),
        capacities=(
            StationCapacity(STATION_A, Decimal("60"), reserved_power_kw=Decimal("10")),
        ),
    )
    station_input = build_station_input(request, STATION_A)
    assert station_input is not None
    assert station_input.station.site_power_cap_kw == pytest.approx(50.0)


# --- evaluate_station: kết luận khả thi ------------------------------------


def test_station_with_headroom_is_admitted():
    request = _request(
        chargers=(_connector(STATION_A),),
        capacities=(StationCapacity(STATION_A, Decimal("60")),),
    )
    admission = evaluate_station(request, STATION_A, time_limit_seconds=10.0)
    assert admission.admitted is True
    assert admission.completion_minute is not None
    # 87.70 kWh * 60% / 0.9 = 58.47 kWh lưới; ở 60 kW cần ~59 phút.
    assert 45 <= admission.completion_minute <= 90


def test_station_saturated_by_existing_sessions_is_rejected():
    connector_a = _connector(STATION_A)
    occupied = _occupancy(connector_a, energy_kwh="100", power_kw="60")
    request = _request(
        chargers=(connector_a,),
        capacities=(StationCapacity(STATION_A, Decimal("60")),),
        occupancy=(occupied,),
    )
    admission = evaluate_station(request, STATION_A, time_limit_seconds=10.0)
    assert admission.admitted is False
    assert admission.proven_infeasible is True


# --- MilpAdmissionScheduler: hành vi đầu-cuối ------------------------------


def test_scheduler_matches_heuristic_when_no_station_context():
    chargers = (_connector(STATION_A),)
    request = _request(chargers=chargers)
    baseline = HeuristicScheduler().optimize(request)
    result = MilpAdmissionScheduler().optimize(request)
    assert result.connector_id == baseline.connector_id
    assert result.expected_cost == baseline.expected_cost
    # Không có bối cảnh trạm thì không được gắn nhãn MILP.
    assert result.method == baseline.method


def test_scheduler_routes_away_from_saturated_station():
    connector_a = _connector(STATION_A)
    connector_b = _connector(STATION_B)
    request = _request(
        chargers=(connector_a, connector_b),
        capacities=(
            StationCapacity(STATION_A, Decimal("60")),
            StationCapacity(STATION_B, Decimal("120")),
        ),
        occupancy=(_occupancy(connector_a, energy_kwh="100", power_kw="60"),),
    )
    # Ngân sách rộng để test khẳng định logic chứ không phụ thuộc tốc độ máy.
    scheduler = MilpAdmissionScheduler(total_budget_seconds=300.0)
    result = scheduler.optimize(request)

    rejected = {a.station_id for a in scheduler.last_admissions if not a.admitted}
    assert rejected == {STATION_A}
    assert result.station_id == STATION_B
    assert result.method == MILP_METHOD


def test_strict_mode_raises_when_every_station_is_proven_infeasible():
    connector_a = _connector(STATION_A)
    request = _request(
        chargers=(connector_a,),
        capacities=(StationCapacity(STATION_A, Decimal("60")),),
        occupancy=(_occupancy(connector_a, energy_kwh="100", power_kw="60"),),
    )
    with pytest.raises(InfeasibleScheduleError):
        MilpAdmissionScheduler(strict=True, total_budget_seconds=300.0).optimize(request)


def test_truncated_horizon_is_not_proven_infeasible():
    # Hạn chót 24 giờ vượt trần chân trời: mô hình chỉ phủ 120 phút đầu nên
    # kết luận vô nghiệm KHÔNG phải bằng chứng cho toàn bộ hạn chót.
    connector_a = _connector(STATION_A)
    request = _request(
        chargers=(connector_a,),
        capacities=(StationCapacity(STATION_A, Decimal("60")),),
        occupancy=(_occupancy(connector_a, energy_kwh="100", power_kw="60"),),
        departure=FAR_DEPARTURE,
    )
    station_input = build_station_input(request, STATION_A)
    assert station_input is not None
    # Không có trần thì 24 giờ ở lưới 15 phút là 96 segment — không giải nổi.
    assert station_input.horizon_end_minute == 120

    admission = evaluate_station(request, STATION_A, time_limit_seconds=10.0)
    assert admission.horizon_truncated is True
    assert admission.admitted is False
    assert admission.proven_infeasible is False


def test_strict_mode_does_not_raise_on_truncated_evidence():
    connector_a = _connector(STATION_A)
    request = _request(
        chargers=(connector_a,),
        capacities=(StationCapacity(STATION_A, Decimal("60")),),
        occupancy=(_occupancy(connector_a, energy_kwh="100", power_kw="60"),),
        departure=FAR_DEPARTURE,
    )
    # Bằng chứng chỉ phủ 120 phút đầu nên không được từ chối hẳn yêu cầu.
    result = MilpAdmissionScheduler(strict=True, total_budget_seconds=300.0).optimize(request)
    assert result.station_id == STATION_A


def test_non_strict_mode_falls_back_instead_of_failing():
    connector_a = _connector(STATION_A)
    request = _request(
        chargers=(connector_a,),
        capacities=(StationCapacity(STATION_A, Decimal("60")),),
        occupancy=(_occupancy(connector_a, energy_kwh="100", power_kw="60"),),
    )
    # Heuristic bỏ qua trần trạm nên vẫn xếp được lịch — đây chính là hành vi
    # hiện tại của sản phẩm, giữ nguyên để không gây hồi quy khi bật MILP.
    result = MilpAdmissionScheduler(strict=False, total_budget_seconds=300.0).optimize(request)
    assert result.station_id == STATION_A
    assert result.method != MILP_METHOD

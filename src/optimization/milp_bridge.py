"""Cầu nối giữa contract xếp lịch của sản phẩm và bộ giải MILP M3.1.

Hai bộ giải trong package này giải hai bài toán khác nhau, không thay thế nhau:

* :class:`~src.optimization.heuristic.HeuristicScheduler` xếp lịch cho **một**
  yêu cầu theo ba khung giá điện, trả về phương án rẻ nhất. Nó không biết gì
  về trần công suất của cả trạm — ``ChargerCandidate.station_power_limit_kw``
  đang được đặt bằng công suất trụ một cách có chủ ý.
* :func:`~src.optimization.station_optimizer.optimize_station` đồng lịch
  **toàn bộ trạm** dưới trần công suất site, trả lời được câu hỏi trạm này
  còn nhận thêm xe này không và sớm nhất bao giờ xong. Nó không biết giá điện.

Ghép nối tiếp: MILP làm cửa kiểm nhận và loại các trạm không đủ công suất,
heuristic xếp giờ rẻ nhất trong số trạm còn lại.

Vì sao quan trọng với mạng lưới thật: nhiều trạm sạc đặt trong hầm chung cư
hoặc trung tâm thương mại có công suất cấp cho cả trạm nhỏ hơn tổng công suất
danh định của các trụ. Bỏ qua trần này thì lịch sinh ra đẹp trên giấy nhưng
nhảy aptomat ngoài đời.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from time import perf_counter

from src.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.optimization.contracts import (
    CandidateRequest,
    FlexibleSession,
    OptimizationStatus,
    SessionPhase,
    StationOptimizationInput,
    StationOptimizationResult,
)
from src.optimization.energy import battery_energy_kwh, required_grid_energy_kwh
from src.optimization.exceptions import InfeasibleScheduleError
from src.optimization.heuristic import HeuristicScheduler
from src.optimization.models import OptimizationRequest, OptimizationResult
from src.optimization.optimizer import SchedulingAlgorithm
from src.optimization.station_optimizer import optimize_station

__all__ = [
    "DEFAULT_HORIZON_CAP_MINUTES",
    "DEFAULT_MAX_MODEL_CELLS",
    "DEFAULT_SLOT_MINUTES",
    "DEFAULT_TOTAL_BUDGET_SECONDS",
    "MILP_METHOD",
    "MilpAdmissionScheduler",
    "StationAdmission",
    "admission_completion_time",
    "build_station_input",
    "evaluate_station",
]

MILP_METHOD = "milp_admission+heuristic_cheapest_first"

# Lưới thời gian của MILP là lựa chọn mô hình hoá nội bộ của cửa kiểm nhận,
# không phải tham số sản phẩm: OptimizationRequest không còn khái niệm slot
# (heuristic xếp lịch theo khoảng liên tục CandidateInterval). M3.1 chỉ chấp
# nhận 5/10/15 phút; 15 là lưới thô nhất, tức mô hình nhỏ nhất và nhanh nhất.
_ALLOWED_SLOT_MINUTES = (5, 10, 15)
DEFAULT_SLOT_MINUTES = 15

# src.domain.charging.ConnectorType chỉ có từ vựng DC của M1. Chuẩn AC
# (``type_2``) không biểu diễn được, nên trạm chỉ có trụ AC sẽ bị bỏ qua và
# rơi về heuristic thay vì bị bịa sang một chuẩn khác.
_CONNECTOR_MAP: dict[str, ConnectorType] = {
    "ccs2": ConnectorType.CCS2,
    "chademo": ConnectorType.CHADEMO,
}

_ADMITTING_STATUSES = frozenset({OptimizationStatus.OPTIMAL, OptimizationStatus.FEASIBLE})

# Đo trên Windows/Python 3.11, chân trời 4 giờ, lưới 15 phút (16 segment),
# ``time_limit_seconds=5``:
#
#   1 trụ DC -> 3.9s | 2 trụ -> 10.6s | 4 trụ -> 33.8s | 8 trụ -> 112.7s
#
# ``time_limit_seconds`` KHÔNG chặn được tổng thời gian: phần lớn chi phí nằm
# ở khâu cvxpy dựng mô hình bằng vòng lặp Python, xảy ra trước khi solver
# chạy. Vì vậy phải chặn theo KÍCH THƯỚC mô hình, không chỉ theo thời gian.
#
# ``cells = số trụ * số segment``. Ngưỡng 32 tương ứng ~2 trụ trên chân trời
# 4 giờ, tức khoảng 10 giây cho một trạm.
DEFAULT_MAX_MODEL_CELLS = 32

# Trần tổng thời gian cho cả một lượt xếp lịch nhiều trạm. Hết ngân sách thì
# các trạm còn lại được coi là "chưa kết luận" và giữ lại cho heuristic.
DEFAULT_TOTAL_BUDGET_SECONDS = 10.0

# Chân trời tối đa mà MILP mô hình hoá, tính từ thời điểm bắt đầu sớm nhất.
#
# Câu hỏi cửa kiểm nhận là "trạm này còn công suất nhận thêm xe SỚM không",
# không phải "có nhận được vào bất kỳ lúc nào trong 24 giờ tới không". Dùng
# nguyên hạn chót của người dùng làm chân trời khiến một yêu cầu "sạc ngay"
# sinh ra mô hình 96 segment, tức 768 ô cho trạm 8 cổng — không giải nổi.
#
# Chân trời luôn được nới đủ để giao hết năng lượng ở công suất tối đa, nếu
# không mọi trạm đều vô nghiệm một cách giả tạo.
DEFAULT_HORIZON_CAP_MINUTES = 120


@dataclass(frozen=True, slots=True)
class StationAdmission:
    """Kết luận của MILP cho một trạm."""

    station_id: uuid.UUID
    admitted: bool
    status: OptimizationStatus
    completion_minute: int | None
    assigned_connector_id: uuid.UUID | None
    reason: str
    horizon_truncated: bool = False

    @property
    def proven_infeasible(self) -> bool:
        """Chỉ đúng khi mô hình phủ trọn hạn chót của người dùng.

        Với chân trời bị cắt ngắn, kết luận vô nghiệm chỉ có nghĩa "không phục
        vụ được trong khoảng thời gian đã mô hình hoá" — vẫn đủ để ưu tiên
        trạm khác, nhưng KHÔNG phải bằng chứng để từ chối hẳn yêu cầu.
        """

        return self.status is OptimizationStatus.INFEASIBLE and not self.horizon_truncated


def _validated_slot_minutes(slot_minutes: int) -> int:
    if slot_minutes not in _ALLOWED_SLOT_MINUTES:
        raise ValueError(f"slot_minutes phải thuộc {_ALLOWED_SLOT_MINUTES}, nhận {slot_minutes}")
    return slot_minutes


def _floor_minutes(origin: datetime, moment: datetime) -> int:
    return int((moment - origin).total_seconds() // 60)


def _ceil_minutes(origin: datetime, moment: datetime) -> int:
    seconds = (moment - origin).total_seconds()
    return int(-((-seconds) // 60))


def _required_energy_kwh(request: OptimizationRequest) -> Decimal:
    return required_grid_energy_kwh(
        battery_energy_kwh(
            request.battery_capacity_kwh, request.current_soc, request.target_soc
        ),
        request.charging_efficiency,
    )


def build_station_input(
    request: OptimizationRequest,
    station_id: uuid.UUID,
    *,
    required_energy_kwh: Decimal | None = None,
    horizon_cap_minutes: int = DEFAULT_HORIZON_CAP_MINUTES,
    slot_minutes: int = DEFAULT_SLOT_MINUTES,
) -> StationOptimizationInput | None:
    """Dựng input MILP cho một trạm, hoặc ``None`` nếu trạm không mô hình hoá được.

    Trả về ``None`` khi trạm không khai báo trần công suất, không có trụ nào
    dùng chuẩn DC mà M1 hiểu được, hoặc cửa sổ thời gian không hợp lệ. Người
    gọi phải coi ``None`` là "không kết luận" và rơi về heuristic, tuyệt đối
    không được hiểu thành "không khả thi".
    """

    capacity = next(
        (item for item in request.station_capacities if item.station_id == station_id),
        None,
    )
    if capacity is None or capacity.usable_power_kw <= 0:
        return None

    candidates = [
        candidate
        for candidate in request.chargers
        if candidate.station_id == station_id
        and candidate.connector_type in _CONNECTOR_MAP
        and candidate.max_power_kw > 0
    ]
    if not candidates:
        return None

    energy = (
        required_energy_kwh
        if required_energy_kwh is not None
        else _required_energy_kwh(request)
    )
    if energy <= 0:
        return None

    origin = request.earliest_start_time
    slot_minutes = _validated_slot_minutes(slot_minutes)
    deadline_end = _ceil_minutes(origin, request.departure_time)
    if deadline_end <= 0:
        return None

    # Nới chân trời đủ để giao hết năng lượng ở công suất khả dụng cao nhất,
    # cộng biên an toàn, rồi cắt theo trần và theo hạn chót thật.
    best_power = max(
        (min(candidate.max_power_kw, request.vehicle_max_power_kw) for candidate in candidates),
        default=Decimal("0"),
    )
    if best_power <= 0:
        return None
    minimal_minutes = int(energy / best_power * 60) + 1
    horizon_end = min(deadline_end, max(horizon_cap_minutes, minimal_minutes * 2))
    horizon_end = ((horizon_end + slot_minutes - 1) // slot_minutes) * slot_minutes
    horizon_end = min(horizon_end, ((deadline_end + slot_minutes - 1) // slot_minutes) * slot_minutes)
    if horizon_end <= 0:
        return None

    connector_types: dict[uuid.UUID, ConnectorType] = {}
    chargers: list[Charger] = []
    for candidate in candidates:
        # Một connector = một "charger" trong từ vựng M1: M1 mô hình hoá độc
        # chiếm ở mức đầu nối, đúng với ràng buộc vật lý của sản phẩm.
        mapped = _CONNECTOR_MAP[candidate.connector_type]
        connector_types[candidate.id] = mapped
        usable = candidate.is_enabled and candidate.is_available
        chargers.append(
            Charger(
                id=str(candidate.id),
                connector_type=mapped,
                max_power_kw=float(
                    min(candidate.max_power_kw, request.vehicle_max_power_kw)
                ),
                status=ChargerStatus.AVAILABLE if usable else ChargerStatus.FAULTED,
            )
        )

    station = Station(
        id=str(station_id),
        site_power_cap_kw=float(capacity.usable_power_kw),
        chargers=chargers,
    )

    sessions: list[FlexibleSession] = []
    for occupancy in request.station_occupancy:
        if occupancy.station_id != station_id:
            continue
        mapped = connector_types.get(occupancy.connector_id)
        if mapped is None or _CONNECTOR_MAP.get(occupancy.connector_type) is not mapped:
            continue
        deadline = _ceil_minutes(origin, occupancy.end)
        if deadline <= 0 or deadline > horizon_end:
            continue
        remaining = float(occupancy.remaining_energy_kwh)
        if remaining <= 0 or occupancy.max_power_kw <= 0:
            continue
        start_minute = max(0, _floor_minutes(origin, occupancy.start))
        charging_now = occupancy.is_charging_now and start_minute == 0
        sessions.append(
            FlexibleSession(
                request_id=str(occupancy.request_id),
                station_id=str(station_id),
                connector_type=mapped,
                earliest_start_minute=0 if charging_now else start_minute,
                energy_deadline_minute=deadline,
                expected_departure_minute=deadline,
                remaining_energy_kwh=remaining,
                max_power_kw=float(occupancy.max_power_kw),
                phase=SessionPhase.CONNECTED_CHARGING
                if charging_now
                else SessionPhase.WAITING,
                charger_id=str(occupancy.connector_id) if charging_now else None,
            )
        )

    earliest = 0
    arrival = min(
        (
            candidate.earliest_arrival_time
            for candidate in candidates
            if candidate.earliest_arrival_time is not None
        ),
        default=None,
    )
    if arrival is not None:
        earliest = max(0, _floor_minutes(origin, arrival))
    if earliest >= horizon_end:
        return None

    candidate_request = CandidateRequest(
        request_id=str(request.request_id),
        station_id=str(station_id),
        connector_type=connector_types[candidates[0].id],
        earliest_start_minute=earliest,
        energy_deadline_minute=horizon_end,
        required_energy_kwh=float(energy),
        max_power_kw=float(
            min(
                request.vehicle_max_power_kw,
                max(candidate.max_power_kw for candidate in candidates),
            )
        ),
    )

    try:
        return StationOptimizationInput(
            current_minute=0,
            horizon_end_minute=horizon_end,
            slot_minutes=slot_minutes,
            station=station,
            existing_sessions=tuple(sessions),
            candidate_request=candidate_request,
        )
    except ValueError:
        # Input vi phạm contract M3.1 (ví dụ hai lịch cam kết mâu thuẫn nhau).
        # Không kết luận gì — để heuristic quyết định.
        return None


def _horizon_was_truncated(
    request: OptimizationRequest, station_input: StationOptimizationInput
) -> bool:
    deadline_end = _ceil_minutes(request.earliest_start_time, request.departure_time)
    return station_input.horizon_end_minute < deadline_end


def _undecided(station_id: uuid.UUID, reason: str) -> StationAdmission:
    """Không kết luận được: giữ trạm lại cho heuristic, tuyệt đối không loại."""

    return StationAdmission(
        station_id=station_id,
        admitted=True,
        status=OptimizationStatus.ERROR,
        completion_minute=None,
        assigned_connector_id=None,
        reason=reason,
    )


def model_cells(station_input: StationOptimizationInput) -> int:
    """Ước lượng kích thước mô hình: số trụ nhân số segment thời gian."""

    segments = station_input.horizon_end_minute // station_input.slot_minutes
    return len(station_input.station.chargers) * segments


def evaluate_station(
    request: OptimizationRequest,
    station_id: uuid.UUID,
    *,
    time_limit_seconds: float,
    required_energy_kwh: Decimal | None = None,
    max_model_cells: int = DEFAULT_MAX_MODEL_CELLS,
    horizon_cap_minutes: int = DEFAULT_HORIZON_CAP_MINUTES,
) -> StationAdmission:
    """Chạy MILP cho một trạm và tóm tắt kết luận."""

    station_input = build_station_input(
        request,
        station_id,
        required_energy_kwh=required_energy_kwh,
        horizon_cap_minutes=horizon_cap_minutes,
    )
    if station_input is not None and model_cells(station_input) > max_model_cells:
        return _undecided(
            station_id,
            f"mô hình quá lớn ({model_cells(station_input)} ô > {max_model_cells}), bỏ qua MILP",
        )
    if station_input is None:
        return _undecided(station_id, "không mô hình hoá được, giữ trạm lại cho heuristic")

    truncated = _horizon_was_truncated(request, station_input)
    result: StationOptimizationResult = optimize_station(
        station_input, time_limit_seconds=time_limit_seconds
    )
    if result.status not in _ADMITTING_STATUSES:
        # TIME_LIMIT/ERROR không phải bằng chứng không khả thi: giữ trạm lại.
        undecided = result.status is not OptimizationStatus.INFEASIBLE
        return StationAdmission(
            station_id=station_id,
            admitted=undecided,
            status=result.status,
            completion_minute=None,
            assigned_connector_id=None,
            reason=result.solver_metadata.termination_reason,
            horizon_truncated=truncated,
        )
    if not result.candidate_served:
        return StationAdmission(
            station_id=station_id,
            admitted=False,
            status=OptimizationStatus.INFEASIBLE,
            completion_minute=None,
            assigned_connector_id=None,
            reason=(
                f"không phục vụ được trong {station_input.horizon_end_minute} phút tới"
                if truncated
                else "trần công suất trạm không đủ cho yêu cầu này"
            ),
            horizon_truncated=truncated,
        )

    assigned = next(
        (
            uuid.UUID(item.charger_id)
            for item in result.assignments
            if item.request_id == str(request.request_id)
        ),
        None,
    )
    return StationAdmission(
        station_id=station_id,
        admitted=True,
        status=result.status,
        completion_minute=result.candidate_completion_minute,
        assigned_connector_id=assigned,
        reason=result.solver_metadata.termination_reason,
        horizon_truncated=truncated,
    )


def admission_completion_time(
    request: OptimizationRequest, admission: StationAdmission
) -> datetime | None:
    """Đổi ``completion_minute`` của MILP về mốc thời gian tuyệt đối."""

    if admission.completion_minute is None:
        return None
    return request.earliest_start_time + timedelta(minutes=admission.completion_minute)


class MilpAdmissionScheduler:
    """Lọc trạm bằng MILP rồi để heuristic xếp giờ rẻ nhất.

    ``strict=False`` (mặc định) giữ nguyên hành vi hiện tại khi MILP loại hết
    trạm: rơi về heuristic trên toàn bộ ứng viên. Bật ``strict=True`` để lịch
    chỉ được sinh khi có bằng chứng khả thi ở cấp trạm — dùng khi đo benchmark
    hoặc khi trần công suất là ràng buộc cứng thật sự.
    """

    def __init__(
        self,
        fallback: SchedulingAlgorithm | None = None,
        *,
        time_limit_seconds: float = 5.0,
        strict: bool = False,
        total_budget_seconds: float = DEFAULT_TOTAL_BUDGET_SECONDS,
        max_model_cells: int = DEFAULT_MAX_MODEL_CELLS,
        horizon_cap_minutes: int = DEFAULT_HORIZON_CAP_MINUTES,
    ) -> None:
        self.fallback: SchedulingAlgorithm = fallback or HeuristicScheduler()
        self.time_limit_seconds = time_limit_seconds
        self.strict = strict
        self.total_budget_seconds = total_budget_seconds
        self.max_model_cells = max_model_cells
        self.horizon_cap_minutes = horizon_cap_minutes
        self.last_admissions: tuple[StationAdmission, ...] = ()

    def optimize(self, request: OptimizationRequest) -> OptimizationResult:
        station_ids = {candidate.station_id for candidate in request.chargers}
        if not station_ids or not request.station_capacities:
            self.last_admissions = ()
            return self.fallback.optimize(request)

        energy = _required_energy_kwh(request)
        admissions: list[StationAdmission] = []
        started = perf_counter()
        for station_id in sorted(station_ids, key=str):
            if perf_counter() - started >= self.total_budget_seconds:
                admissions.append(
                    _undecided(station_id, "hết ngân sách thời gian cho MILP")
                )
                continue
            admissions.append(
                evaluate_station(
                    request,
                    station_id,
                    time_limit_seconds=self.time_limit_seconds,
                    required_energy_kwh=energy,
                    max_model_cells=self.max_model_cells,
                    horizon_cap_minutes=self.horizon_cap_minutes,
                )
            )
        self.last_admissions = tuple(admissions)
        admissions_tuple = self.last_admissions

        admitted = {item.station_id for item in admissions_tuple if item.admitted}
        narrowed = tuple(
            candidate
            for candidate in request.chargers
            if candidate.station_id in admitted
        )
        if not narrowed:
            # Chỉ được từ chối hẳn khi mọi trạm đều vô nghiệm trên mô hình phủ
            # TRỌN hạn chót. Chân trời bị cắt ngắn không chứng minh được điều
            # gì về phần thời gian còn lại, nên phải rơi về heuristic.
            if self.strict and all(item.proven_infeasible for item in admissions_tuple):
                raise InfeasibleScheduleError(
                    "Trần công suất của mọi trạm ứng viên không đủ cho yêu cầu này"
                )
            return self.fallback.optimize(request)

        result = self.fallback.optimize(replace(request, chargers=narrowed))
        decisive = _ADMITTING_STATUSES | {OptimizationStatus.INFEASIBLE}
        if not any(item.status in decisive for item in admissions_tuple):
            # Mọi trạm đều "chưa kết luận" (hết ngân sách, mô hình quá lớn,
            # hoặc không mô hình hoá được). MILP không đóng góp bằng chứng nào
            # nên không gắn nhãn sai sự thật.
            return result
        return replace(result, method=MILP_METHOD)

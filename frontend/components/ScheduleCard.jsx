"use client";

import { StatusBadge } from "@/components/StatusBadge";
import { formatDateTime, formatNumber } from "@/lib/format";

export function ScheduleCard({ schedule }) {
  if (!schedule) return null;
  const noShow = schedule.release_reason === "no_show";
  return (
    <section className="card schedule-card">
      <div className="card-header">
        <div><span className="overline">LỊCH SẠC</span><h2>Phương án sạc</h2></div>
        <StatusBadge status={schedule.status} />
      </div>
      <div className="schedule-summary">
        <div className="summary-item"><small>Đến trạm trước</small><strong>{formatDateTime(schedule.arrival_due_at)}</strong></div>
        <div className="summary-item"><small>Giữ chỗ đến</small><strong>{formatDateTime(schedule.hold_until)}</strong></div>
        <div className="summary-item"><small>Bắt đầu sạc</small><strong>{formatDateTime(schedule.planned_start_time)}</strong></div>
        <div className="summary-item"><small>Kết thúc</small><strong>{formatDateTime(schedule.planned_end_time)}</strong></div>
        <div className="summary-item"><small>Năng lượng</small><strong>{formatNumber(schedule.expected_energy_kwh, " kWh")}</strong></div>
        <div className="summary-item"><small>SoC dự kiến</small><strong>{formatNumber(schedule.expected_final_soc, "%")}</strong></div>
        <div className="summary-item"><small>Chi phí dự kiến</small><strong>{schedule.expected_cost == null ? "Chưa xác định" : formatNumber(schedule.expected_cost, " đ")}</strong></div>
      </div>
      {noShow && (
        <div className="alert alert-warning">
          Lịch đã được giải phóng do chưa check-in trước {formatDateTime(schedule.hold_until)}. Bạn có thể chủ động tìm phương án mới.
        </div>
      )}
      {schedule.optimization_reason?.is_partial_fulfillment && (
        <div className="alert alert-warning">
          Deadline hiện tại không đủ để đạt {schedule.optimization_reason.requested_target_soc}%. Hệ thống dự kiến đạt tối đa {formatNumber(schedule.expected_final_soc, "%")}.
        </div>
      )}
    </section>
  );
}

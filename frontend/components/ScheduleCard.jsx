"use client";

import { StatusBadge } from "@/components/StatusBadge";
import { formatDateTime, formatNumber } from "@/lib/format";

const VISIBLE_SCHEDULE_STATUSES = new Set(["proposed", "confirmed", "active"]);

export function isVisibleChargingSchedule(schedule) {
  return Boolean(schedule)
    && (VISIBLE_SCHEDULE_STATUSES.has(schedule.status) || schedule.release_reason === "no_show");
}

function scheduleHeading(schedule) {
  if (schedule.release_reason === "no_show") return "Lịch sạc đã giải phóng";
  if (schedule.status === "active") return "Lịch sạc đang thực hiện";
  if (schedule.status === "confirmed") return "Lịch sạc đã xác nhận";
  return "Phương án sạc đề xuất";
}

export function ScheduleCard({ schedule, station = null, compact = false, busy = false, onExtendHold = null }) {
  if (!schedule) return null;
  const noShow = schedule.release_reason === "no_show";
  return (
    <section className={`schedule-card charging-schedule-card${compact ? " compact" : ""}`}>
      <div className="card-header">
        <div><StatusBadge status={schedule.status} /><h2>{scheduleHeading(schedule)}</h2></div>
        <span className="charging-schedule-date"><small>{formatDateTime(schedule.planned_start_time)}</small><strong>{station?.name || "Trạm đã chọn"}</strong></span>
      </div>
      <div className="charging-schedule-route"><strong>{station?.name || "Trạm đã chọn"}</strong><span>{schedule.route_distance_km == null ? "" : `${formatNumber(schedule.route_distance_km, " km")} · `}{schedule.route_duration_minutes == null ? "Chưa có thời gian di chuyển" : `${formatNumber(schedule.route_duration_minutes, " phút")} di chuyển`}</span></div>
      <div className="charging-schedule-metrics">
        <span><small>SoC dự kiến</small><strong>{formatNumber(schedule.expected_final_soc, "%")}</strong></span>
        <span><small>Năng lượng dự kiến</small><strong>{formatNumber(schedule.expected_energy_kwh, " kWh")}</strong></span>
        <span><small>Chi phí dự kiến</small><strong>{schedule.expected_cost == null ? "—" : formatNumber(schedule.expected_cost, " đ")}</strong></span>
      </div>
      {!compact && <details className="charging-schedule-details"><summary>Xem chi tiết <span aria-hidden="true">›</span></summary><div className="schedule-summary">
        <div className="summary-item"><small>Đến trạm trước</small><strong>{formatDateTime(schedule.arrival_due_at)}</strong></div>
        <div className="summary-item"><small>Thời gian di chuyển</small><strong>{schedule.route_duration_minutes == null ? "Chưa xác định" : formatNumber(schedule.route_duration_minutes, " phút")}</strong></div>
        <div className="summary-item"><small>Buffer giao thông/check-in</small><strong>{formatNumber(schedule.optimization_reason?.arrival_buffer_minutes, " phút")}</strong></div>
        <div className="summary-item"><small>Giữ chỗ đến</small><strong>{formatDateTime(schedule.hold_until)}</strong></div>
        <div className="summary-item"><small>Bắt đầu sạc</small><strong>{formatDateTime(schedule.planned_start_time)}</strong></div>
        <div className="summary-item"><small>Kết thúc</small><strong>{formatDateTime(schedule.planned_end_time)}</strong></div>
        {schedule.optimization_reason?.hold_extension_total_fee_vnd != null && <div className="summary-item"><small>Phí giữ thêm đã cam kết</small><strong>{formatNumber(schedule.optimization_reason.hold_extension_total_fee_vnd, " đ")}</strong></div>}
      </div></details>}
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
      {schedule.status === "confirmed" && onExtendHold && (
        <div className="schedule-hold-extension">
          <p>Đến muộn? Có thể giữ thêm thời gian với phí tính theo từng phút. Đây là phí cam kết dự kiến, chưa phải giao dịch thanh toán.</p>
          <button type="button" className="button button-secondary" disabled={busy} onClick={() => onExtendHold(schedule, 10)}>
            {busy ? "Đang xử lý…" : "Xem phí giữ thêm 10 phút"}
          </button>
        </div>
      )}
    </section>
  );
}

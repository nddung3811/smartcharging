"use client";

import { StatusBadge } from "@/components/StatusBadge";
import { formatDateTime, formatNumber } from "@/lib/format";

export function ScheduleCard({ schedule, busy = false, onExtendHold = null }) {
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
        <div className="summary-item"><small>Thời gian di chuyển</small><strong>{schedule.route_duration_minutes == null ? "Chưa xác định" : formatNumber(schedule.route_duration_minutes, " phút")}</strong></div>
        <div className="summary-item"><small>Buffer giao thông/check-in</small><strong>{formatNumber(schedule.optimization_reason?.arrival_buffer_minutes, " phút")}</strong></div>
        <div className="summary-item"><small>Giữ chỗ đến</small><strong>{formatDateTime(schedule.hold_until)}</strong></div>
        <div className="summary-item"><small>Bắt đầu sạc</small><strong>{formatDateTime(schedule.planned_start_time)}</strong></div>
        <div className="summary-item"><small>Kết thúc</small><strong>{formatDateTime(schedule.planned_end_time)}</strong></div>
        <div className="summary-item"><small>Năng lượng</small><strong>{formatNumber(schedule.expected_energy_kwh, " kWh")}</strong></div>
        <div className="summary-item"><small>SoC dự kiến</small><strong>{formatNumber(schedule.expected_final_soc, "%")}</strong></div>
        <div className="summary-item"><small>Chi phí dự kiến</small><strong>{schedule.expected_cost == null ? "Chưa xác định" : formatNumber(schedule.expected_cost, " đ")}</strong></div>
        {schedule.optimization_reason?.hold_extension_total_fee_vnd != null && <div className="summary-item"><small>Phí giữ thêm đã cam kết</small><strong>{formatNumber(schedule.optimization_reason.hold_extension_total_fee_vnd, " đ")}</strong></div>}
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

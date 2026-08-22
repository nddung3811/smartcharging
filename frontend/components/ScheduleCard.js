"use client";

import { useRouter } from "next/navigation";
import { StatusBadge } from "@/components/StatusBadge";
import { formatDateTime, formatNumber } from "@/lib/format";
import { isProposalActive, publicEquipmentName } from "@/lib/vehicle-image";

export function ScheduleCard({ schedule, busy = false }) {
  const router = useRouter();
  if (!schedule) return null;
  const recommendations = schedule.optimization_reason?.station_recommendations || [];
  function showOnMap(stationId) {
    const selected = { ...schedule, station_id: stationId || schedule.station_id };
    localStorage.setItem("smartcharging:selected-schedule", JSON.stringify(selected));
    window.dispatchEvent(new CustomEvent("smartcharging:schedule-selected", { detail: { schedule: selected } }));
    router.push(`/dashboard?proposal=${encodeURIComponent(schedule.id)}`);
  }
  return (
    <section className="card schedule-card">
      <div className="card-header"><div><span className="overline">LỊCH SẠC</span><h2>Phương án sạc</h2></div><StatusBadge status={schedule.status}/></div>
      <div className="schedule-summary">
        <div className="summary-item"><small>Bắt đầu</small><strong>{formatDateTime(schedule.planned_start_time)}</strong></div>
        <div className="summary-item"><small>Kết thúc</small><strong>{formatDateTime(schedule.planned_end_time)}</strong></div>
        <div className="summary-item"><small>Năng lượng</small><strong>{formatNumber(schedule.expected_energy_kwh, " kWh")}</strong></div>
        <div className="summary-item"><small>SoC dự kiến</small><strong>{formatNumber(schedule.expected_final_soc, "%")}</strong></div>
        <div className="summary-item"><small>Tổng tiền điện dự kiến</small><strong>{schedule.expected_cost == null ? "Chưa xác định" : formatNumber(schedule.expected_cost, " đ")}</strong></div>
      </div>
      {schedule.optimization_reason?.is_partial_fulfillment && (
        <div className="alert alert-warning">
          Deadline hiện tại không đủ để đạt {schedule.optimization_reason.requested_target_soc}%. Hệ thống đã chọn trụ nhanh nhất khả dụng và dự kiến đạt tối đa {formatNumber(schedule.expected_final_soc, "%")}.
        </div>
      )}
      {isProposalActive(schedule) && recommendations.length > 0 && (
        <div className="station-recommendations">
          <div className="card-header"><h2>Chọn trạm phù hợp</h2><small>{recommendations.length} đề xuất</small></div>
          {recommendations.map((item, index) => (
            <button
              type="button"
              className={`station-option${item.station_id === schedule.station_id ? " recommended" : ""}`}
              key={item.station_id}
              disabled={busy}
              onClick={() => showOnMap(item.station_id)}
            >
              <span><strong>{index + 1}. {item.station_name}</strong><small>{publicEquipmentName(item.charger_name || item.charger_code)} · {formatNumber(item.connector_max_power_kw || item.max_planned_power_kw, " kW")}</small><small>{item.route_distance_km == null ? "Chưa có dữ liệu tuyến đường" : `${formatNumber(item.route_distance_km, " km")} · ${formatNumber(item.route_duration_minutes, " phút")}`}</small></span>
              <span><small>Bắt đầu · công suất</small><strong>{formatDateTime(item.planned_start_time)} · {formatNumber(item.max_planned_power_kw, " kW")}</strong></span>
              <span><small>Giá người dùng</small><strong>{formatNumber(item.user_energy_fee, " đ")}</strong></span>
            </button>
          ))}
          <small className="muted">Chọn một đề xuất để xem trạng thái trạm và đường đi trên bản đồ trước khi xác nhận.</small>
        </div>
      )}
      {isProposalActive(schedule) && recommendations.length === 0 && (
        <div className="form-actions">
          <button type="button" className="button button-primary" disabled={busy} onClick={() => showOnMap(schedule.station_id)}>
            Xem trạm trên bản đồ
          </button>
        </div>
      )}
    </section>
  );
}

import { StatusBadge } from "@/components/StatusBadge";
import { formatDateTime, formatNumber } from "@/lib/format";

export function ScheduleCard({ schedule, onConfirm, busy = false }) {
  if (!schedule) return null;
  const maxPower = Math.max(...(schedule.slots || []).map((slot) => Number(slot.planned_power_kw)), 1);
  const recommendations = schedule.optimization_reason?.station_recommendations || [];
  return (
    <section className="card schedule-card">
      <div className="card-header"><div><span className="overline">LỊCH TỐI ƯU</span><h2>Phương án sạc #{schedule.version}</h2></div><StatusBadge status={schedule.status}/></div>
      <div className="schedule-summary">
        <div className="summary-item"><small>Bắt đầu</small><strong>{formatDateTime(schedule.planned_start_time)}</strong></div>
        <div className="summary-item"><small>Kết thúc</small><strong>{formatDateTime(schedule.planned_end_time)}</strong></div>
        <div className="summary-item"><small>Năng lượng</small><strong>{formatNumber(schedule.expected_energy_kwh, " kWh")}</strong></div>
        <div className="summary-item"><small>SoC dự kiến</small><strong>{formatNumber(schedule.expected_final_soc, "%")}</strong></div>
        <div className="summary-item"><small>Tổng tiền điện dự kiến</small><strong>{schedule.expected_cost == null ? "Chưa xác định" : formatNumber(schedule.expected_cost, " đ")}</strong></div>
        <div className="summary-item"><small>Phương pháp</small><strong>{schedule.optimization_method}</strong></div>
      </div>
      {schedule.status === "proposed" && recommendations.length > 0 && (
        <div className="station-recommendations">
          <div className="card-header"><h2>Chọn trạm phù hợp</h2><small>{recommendations.length} đề xuất</small></div>
          {recommendations.map((item, index) => (
            <button
              type="button"
              className={`station-option${item.station_id === schedule.station_id ? " recommended" : ""}`}
              key={item.station_id}
              disabled={busy}
              onClick={() => onConfirm?.(schedule.id, item.station_id)}
            >
              <span><strong>{index + 1}. {item.station_name}</strong><small>{item.route_distance_km == null ? "Chưa có dữ liệu tuyến đường" : `${formatNumber(item.route_distance_km, " km")} · ${formatNumber(item.route_duration_minutes, " phút")}`}</small></span>
              <span><small>Bắt đầu · công suất</small><strong>{formatDateTime(item.planned_start_time)} · {formatNumber(item.max_planned_power_kw, " kW")}</strong></span>
              <span><small>Giá người dùng</small><strong>{formatNumber(item.user_energy_fee, " đ")}</strong></span>
            </button>
          ))}
          <small className="muted">Giá người dùng cố định 3.858 đ/kWh. Hệ thống tự chọn giờ điện đầu vào phù hợp để giảm chi phí vận hành.</small>
        </div>
      )}
      {schedule.status === "proposed" && recommendations.length === 0 && (
        <div className="form-actions">
          <button type="button" className="button button-primary" disabled={busy} onClick={() => onConfirm?.(schedule.id, schedule.station_id)}>
            {busy ? "Đang xác nhận…" : "Chọn trạm và xác nhận lịch"}
          </button>
        </div>
      )}
      <div className="timeline">
        <div className="card-header"><h2>Các khoảng sạc</h2><small>{schedule.slots?.length || 0} slots</small></div>
        {(schedule.slots || []).map((slot) => (
          <div className="slot" key={slot.id || slot.sequence_number}>
            <span>{new Date(slot.start_time).toLocaleTimeString("vi-VN", {hour:"2-digit",minute:"2-digit"})} — {new Date(slot.end_time).toLocaleTimeString("vi-VN", {hour:"2-digit",minute:"2-digit"})}</span>
            <span className="power-bar"><i style={{width:`${Number(slot.planned_power_kw) / maxPower * 100}%`}}/></span>
            <strong>{formatNumber(slot.planned_power_kw, " kW")}</strong>
          </div>
        ))}
      </div>
    </section>
  );
}

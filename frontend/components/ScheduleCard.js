import { StatusBadge } from "@/components/StatusBadge";
import { formatDateTime, formatNumber } from "@/lib/format";

export function ScheduleCard({ schedule }) {
  if (!schedule) return null;
  const maxPower = Math.max(...(schedule.slots || []).map((slot) => Number(slot.planned_power_kw)), 1);
  return (
    <section className="card schedule-card">
      <div className="card-header"><div><span className="overline">LỊCH TỐI ƯU</span><h2>Phương án sạc #{schedule.version}</h2></div><StatusBadge status={schedule.status}/></div>
      <div className="schedule-summary">
        <div className="summary-item"><small>Bắt đầu</small><strong>{formatDateTime(schedule.planned_start_time)}</strong></div>
        <div className="summary-item"><small>Kết thúc</small><strong>{formatDateTime(schedule.planned_end_time)}</strong></div>
        <div className="summary-item"><small>Năng lượng</small><strong>{formatNumber(schedule.expected_energy_kwh, " kWh")}</strong></div>
        <div className="summary-item"><small>SoC dự kiến</small><strong>{formatNumber(schedule.expected_final_soc, "%")}</strong></div>
        <div className="summary-item"><small>Chi phí dự kiến</small><strong>{schedule.expected_cost == null ? "Chưa xác định" : formatNumber(schedule.expected_cost)}</strong></div>
        <div className="summary-item"><small>Phương pháp</small><strong>{schedule.optimization_method}</strong></div>
      </div>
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

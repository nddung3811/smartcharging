"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/domain";
import { resolveSessionEquipment } from "@/lib/charging-session";
import { formatDateTime, formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";
import { ScheduleCard } from "@/components/ScheduleCard";
import { NavIcon } from "@/components/Icons";
import Image from "next/image";
import { publicEquipmentName, vehicleImage } from "@/lib/vehicle-image";

export default function ChargingPage() {
  const [data, setData] = useState(null);
  const [summaries, setSummaries] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [historyDetail, setHistoryDetail] = useState(null);

  const load = useCallback(async () => {
    try {
      const [sessions, history, schedules, vehicles] = await Promise.all([
        api.mySessions(), api.mySessionHistory(), api.mySchedules(), api.vehicles(),
      ]);
      const stationIds = [...new Set([...sessions, ...history].map((session) => session.station_id).filter(Boolean))];
      const stations = await Promise.all(stationIds.map((id) => api.station(id).catch(() => null)));
      setData({ sessions, history, schedules, vehicles, stations: stations.filter(Boolean) });
      const resolved = await Promise.all(
        sessions.map(async (session) => {
          try { return [session.id, await api.sessionSummary(session.id)]; }
          catch { return [session.id, null]; }
        }),
      );
      setSummaries(Object.fromEntries(resolved));
      setError("");
    } catch (loadError) {
      setError(loadError.message);
    }
  }, []);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!historyDetail) return undefined;
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setHistoryDetail(null);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [historyDetail]);
  useEffect(() => {
    if (!data?.sessions.length) return undefined;
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [data?.sessions.length, load]);

  async function plugSession(session) {
    setBusy(`plug:${session.id}`); setError("");
    try { await api.plugScheduledSession(session.id); await load(); }
    catch (actionError) { setError(actionError.message); }
    finally { setBusy(""); }
  }

  async function unplugSession(session) {
    setBusy(`unplug:${session.id}`); setError("");
    try {
      await api.unplugSession(session.id, {
        event_id: crypto.randomUUID(), occurred_at: new Date().toISOString(),
      });
      await load();
    } catch (actionError) { setError(actionError.message); }
    finally { setBusy(""); }
  }

  async function extendScheduleHold(schedule, minutes) {
    setBusy(`extend:${schedule.id}`); setError("");
    try {
      const quote = await api.quoteScheduleHoldExtension(schedule.id, minutes);
      const accepted = window.confirm(
        `Giữ thêm ${quote.minutes} phút đến ${formatDateTime(quote.extended_hold_until)} với phí dự kiến ${formatNumber(quote.fee_vnd, " đ")}?`,
      );
      if (!accepted) return;
      await api.extendScheduleHold(schedule.id, {
        minutes: quote.minutes,
        idempotency_key: crypto.randomUUID(),
        accepted_fee_vnd: quote.fee_vnd,
        accept_fee: true,
      });
      await load();
    } catch (actionError) { setError(actionError.message); }
    finally { setBusy(""); }
  }

  if (!data) return <LoadingBlock />;
  const vehicleById = Object.fromEntries(data.vehicles.map((item) => [item.id, item]));

  return <>
    <header className="page-header"><div><span className="overline">SMART CHARGING</span><h1>Theo dõi lịch sạc xe</h1><p>Xem lịch, mức pin và trạng thái sạc được cập nhật theo thời gian thực.</p></div><button className="button button-secondary" onClick={load}>↻ Làm mới</button></header>
    {error && <div className="alert alert-error">{error}</div>}

    {!data.sessions.length ? <section className="card empty-state"><h3>Không có xe nào đang giữ cổng sạc</h3><p>Lịch đã xác nhận sẽ xuất hiện tại đây. Phiên sạc chỉ bắt đầu sau khi xe check-in và cắm sạc thực tế.</p></section> : (
      <div className="charging-fleet-grid">
        {data.sessions.map((session) => <SessionCard
          key={session.id}
          session={session}
          vehicle={vehicleById[session.vehicle_id]}
          equipment={resolveSessionEquipment(session, data.stations)}
          summary={summaries[session.id]}
          busy={busy}
          onPlug={plugSession}
          onUnplug={unplugSession}
        />)}
      </div>
    )}

    {data.schedules.filter((schedule) => ["proposed", "confirmed"].includes(schedule.status) || schedule.release_reason === "no_show").map((schedule) => <ScheduleCard key={schedule.id} schedule={schedule} busy={busy === `extend:${schedule.id}`} onExtendHold={extendScheduleHold} />)}

    <section className="charging-history-section">
      <div className="charging-history-heading">
        <div><span className="overline">DỮ LIỆU PHIÊN SẠC</span><h2>Lịch sử sạc thực tế</h2></div>
        <small>{data.history.length} phiên</small>
      </div>
      {!data.history.length ? (
        <div className="card empty-state"><h3>Chưa có phiên sạc đã hoàn tất</h3><p>Số liệu thực tế sẽ xuất hiện sau khi xe được rút khỏi trụ.</p></div>
      ) : (
        <div className="charging-history-list">
          {data.history.map((session) => <SessionHistoryCard
            key={session.id}
            session={session}
            vehicle={vehicleById[session.vehicle_id]}
            equipment={resolveSessionEquipment(session, data.stations)}
            onOpen={() => setHistoryDetail(session)}
          />)}
        </div>
      )}
    </section>
    {historyDetail && <SessionHistoryDialog
      session={historyDetail}
      vehicle={vehicleById[historyDetail.vehicle_id]}
      equipment={resolveSessionEquipment(historyDetail, data.stations)}
      onClose={() => setHistoryDetail(null)}
    />}
  </>;
}

function SessionCard({ session, vehicle, equipment, summary, busy, onPlug, onUnplug }) {
  const waiting = session.status === "starting";
  const plugged = Boolean(session.plugged_at);
  const full = session.status === "charge_finished";
  const stopped = ["stopped", "failed"].includes(session.status);
  const reached = Number(session.current_soc) >= Number(session.target_soc);
  const title = waiting
    ? (plugged ? "Đã cắm · chờ đến giờ sạc" : "Đã xác nhận · chưa cắm sạc")
    : full ? "Pin đã đầy 100% · chờ rút đầu nối"
      : stopped ? "Đã dừng cấp điện · chờ trả trụ"
          : reached ? "Đã đạt mức yêu cầu · tiếp tục sạc đến 100%"
          : "Đang sạc tự động";
  const guidance = waiting
    ? plugged ? `Đã cắm lúc ${formatDateTime(session.plugged_at)}; hệ thống sẽ cấp điện theo khung giờ đã xác nhận.` : "Hãy check-in và cắm xe trước khi hết thời gian giữ chỗ; hệ thống không tự ghi nhận cắm sạc."
    : full ? `Pin đạt 100% lúc ${formatDateTime(session.charging_completed_at)} · Phí giữ trụ ${formatNumber(summary?.idle_fee, " đ")}`
      : stopped ? "Lịch/yêu cầu đã kết thúc; hãy rút đầu nối để trả trụ."
        : reached ? `Đạt mốc ${session.target_soc}% lúc ${formatDateTime(session.target_reached_at)}; tiếp tục sạc đến 100%.`
          : summary?.estimated_completion_at ? `Dự kiến đầy pin ${formatDateTime(summary.estimated_completion_at)}` : "Đang tính thời gian đầy pin";
  return <section className="card live-charge-card">
    <div className="live-charge-vehicle">
      <Image
        src={vehicleImage(vehicle)}
        alt={vehicle?.vehicle_model?.display_name || "Xe điện"}
        width={1200}
        height={675}
        sizes="(max-width: 720px) 100vw, 720px"
      />
      <div className="live-charge-state">
        <StatusBadge status={session.status} />
        <strong>{title}</strong>
        <h2>{vehicle?.vehicle_model?.display_name || "Xe điện"}</h2>
        <small>{vehicle?.license_plate || "Chưa có biển số"}</small>
      </div>
      <span className="live-charge-soc"><small>SoC thời gian thực</small><strong>{formatNumber(session.current_soc, "%")}</strong></span>
      <div className="live-charge-overlay">
        <div className="live-charge-equipment">
          <strong>{equipment.stationName}</strong>
          <span>{publicEquipmentName(equipment.chargerName)}{equipment.chargerPowerKw == null ? "" : ` · tối đa ${formatNumber(equipment.chargerPowerKw, " kW")}`}</span>
        </div>
        <div className="live-charge-metrics">
          <span><small>Công suất hiện tại</small><strong>{formatNumber(session.current_power_kw, " kW")}</strong></span>
          <span><small>Đã nạp</small><strong>{formatNumber(session.delivered_energy_kwh, " kWh")}</strong></span>
          <span><small>Tổng tạm tính</small><strong>{formatNumber(summary?.estimated_current_total, " đ")}</strong></span>
        </div>
        <p>{guidance}</p>
        <div className="live-charge-actions">
          {waiting && !plugged && <button className="button button-primary" disabled={Boolean(busy)} onClick={() => onPlug(session)}>{busy === `plug:${session.id}` ? "Đang cắm…" : "Cắm sạc"}</button>}
          {(!waiting || plugged) && <button className="button button-danger" disabled={Boolean(busy)} onClick={() => onUnplug(session)}>{busy === `unplug:${session.id}` ? "Đang rút…" : "Rút sạc và trả trụ"}</button>}
        </div>
        <div className={`power-bar soc-live-progress${session.status === "charging" ? " is-updating" : ""}`}><i style={{ width: `${Math.min(Number(session.current_soc || 0), 100)}%` }} /></div>
      </div>
    </div>
  </section>;
}

function SessionHistoryCard({ session, vehicle, equipment, onOpen }) {
  const actualTotal = session.actual_cost ?? session.total_amount;
  return <button type="button" className="card charging-history-card" onClick={onOpen}>
    <div className="charging-history-title">
      <div><h3>{vehicle?.vehicle_model?.display_name || "Xe điện"}</h3><small>{vehicle?.license_plate || "Chưa có biển số"}</small></div>
      <StatusBadge status="completed" />
    </div>
    <div className="charging-history-equipment">
      <strong>{equipment.stationName}</strong>
      <span>{publicEquipmentName(equipment.chargerName)}</span>
    </div>
    <span className="charging-history-date"><small>Thời gian sạc</small><strong>{formatDateTime(session.started_at || session.plugged_at)}</strong></span>
    <span className="charging-history-total"><small>Tổng tiền</small><strong>{formatNumber(actualTotal, " đ")}</strong></span>
    <NavIcon name="chevron-right" />
  </button>;
}

function SessionHistoryDialog({ session, vehicle, equipment, onClose }) {
  const finalSoc = session.end_soc ?? session.current_soc;
  const actualTotal = session.actual_cost ?? session.total_amount;
  return <div className="charging-history-modal" role="presentation" onMouseDown={(event) => {
    if (event.target === event.currentTarget) onClose();
  }}>
    <section className="charging-history-dialog" role="dialog" aria-modal="true" aria-labelledby="charging-history-title">
      <header>
        <div><span className="overline">CHI TIẾT PHIÊN SẠC</span><h2 id="charging-history-title">{vehicle?.vehicle_model?.display_name || "Xe điện"}</h2><small>{vehicle?.license_plate || "Chưa có biển số"}</small></div>
        <button type="button" className="vehicle-picker-close" onClick={onClose} aria-label="Đóng"><NavIcon name="close" /></button>
      </header>
      <div className="charging-history-dialog-status"><StatusBadge status="completed" /><strong>{equipment.stationName}</strong><span>{publicEquipmentName(equipment.chargerName)}{equipment.chargerPowerKw == null ? "" : ` · tối đa ${formatNumber(equipment.chargerPowerKw, " kW")}`}</span></div>
      <div className="charging-history-dialog-grid">
        <span><small>SoC bắt đầu</small><strong>{formatNumber(session.start_soc, "%")}</strong></span>
        <span><small>SoC kết thúc</small><strong>{formatNumber(finalSoc, "%")}</strong></span>
        <span><small>Điện năng đã nạp</small><strong>{formatNumber(session.delivered_energy_kwh, " kWh")}</strong></span>
        <span><small>Tiền điện</small><strong>{formatNumber(session.energy_fee, " đ")}</strong></span>
        <span><small>Phí giữ trụ</small><strong>{formatNumber(session.idle_fee, " đ")}</strong></span>
        <span className="is-total"><small>Tổng tiền thực tế</small><strong>{formatNumber(actualTotal, " đ")}</strong></span>
      </div>
      <div className="charging-history-dialog-time">
        <span><small>Bắt đầu</small><strong>{formatDateTime(session.started_at || session.plugged_at)}</strong></span>
        <span><small>Kết thúc</small><strong>{formatDateTime(session.ended_at || session.unplugged_at)}</strong></span>
      </div>
    </section>
  </div>;
}

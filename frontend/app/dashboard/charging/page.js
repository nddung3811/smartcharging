"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/domain";
import { resolveSessionEquipment } from "@/lib/charging-session";
import { formatDateTime, formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";
import { ScheduleCard } from "@/components/ScheduleCard";

export default function ChargingPage() {
  const [data, setData] = useState(null);
  const [summaries, setSummaries] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      const [sessions, requests, schedules, vehicles, stations] = await Promise.all([
        api.mySessions(), api.requests(), api.mySchedules(), api.vehicles(), api.stations(),
      ]);
      setData({ sessions, requests, schedules, vehicles, stations });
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

  if (!data) return <LoadingBlock />;
  const vehicleById = Object.fromEntries(data.vehicles.map((item) => [item.id, item]));

  return <>
    <header className="page-header"><div><span className="overline">SMART CHARGING</span><h1>Điều phối sạc nhiều xe</h1><p>Cắm/rút từng xe, theo dõi SoC realtime và các lịch sạc độc lập.</p></div><button className="button button-secondary" onClick={load}>↻ Làm mới</button></header>
    {error && <div className="alert alert-error">{error}</div>}

    {!data.sessions.length ? <section className="card empty-state"><h3>Không có xe nào đang giữ cổng sạc</h3><p>Lịch đã xác nhận sẽ xuất hiện tại đây và tự giả lập cắm sạc khi đến giờ.</p></section> : (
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

    {data.schedules.filter((schedule) => schedule.status === "proposed").map((schedule) => <ScheduleCard key={schedule.id} schedule={schedule} busy={Boolean(busy)} />)}

    <section className="card" style={{ marginTop: 18 }}><div className="card-header"><h2>Lịch sử yêu cầu</h2><small>{data.requests.length}</small></div>{data.requests.map((request) => {
      const vehicle = vehicleById[request.vehicle_id];
      return <div className="data-row" key={request.id}><span><strong>{vehicle?.vehicle_model?.display_name || "Xe điện"}</strong><small>{vehicle?.license_plate || "Chưa có biển số"}</small></span><strong>{request.current_soc}% → {request.target_soc}%</strong><span>{formatDateTime(request.departure_time)}</span><StatusBadge status={request.status} /></div>;
    })}</section>
  </>;
}

function SessionCard({ session, vehicle, equipment, summary, busy, onPlug, onUnplug }) {
  const waiting = session.status === "starting";
  const plugged = Boolean(session.plugged_at);
  const full = session.status === "charge_finished";
  const stopped = ["stopped", "failed"].includes(session.status);
  const reached = Number(session.current_soc) >= Number(session.target_soc);
  const title = waiting
    ? (plugged ? "Đã cắm · chờ giờ sạc tối ưu" : "Đã xác nhận · chưa cắm sạc")
    : full ? "Pin đã đầy 100% · chờ rút đầu nối"
      : stopped ? "Đã dừng cấp điện · chờ trả trụ"
        : reached ? "Đã đạt mức yêu cầu · tiếp tục sạc đến 100%"
          : "Đang sạc tự động";
  return <section className="card live-charge-card">
    <div className="card-header"><div><span className="overline">{vehicle?.vehicle_model?.display_name || "XE ĐIỆN"}</span><h2>{title}</h2><small>{vehicle?.license_plate || "Chưa có biển số"} · {equipment.stationName}</small><small>{equipment.chargerName}{equipment.chargerPowerKw == null ? "" : ` · công suất tối đa ${formatNumber(equipment.chargerPowerKw, " kW")}`} · Session {session.id.slice(0, 8)}</small></div><StatusBadge status={session.status} /></div>
    <div className="dashboard-grid"><Metric label="SoC hiện tại" value={formatNumber(session.current_soc, "%")} /><Metric label="Công suất" value={formatNumber(session.current_power_kw, " kW")} /><Metric label="Đã nạp" value={formatNumber(session.delivered_energy_kwh, " kWh")} /><Metric label="Tổng tạm tính" value={formatNumber(summary?.estimated_current_total, " đ")} /></div>
    <div className="power-bar"><i style={{ width: `${Math.min(Number(session.current_soc || 0), 100)}%` }} /></div>
    <p>{waiting
      ? plugged ? `Đã cắm lúc ${formatDateTime(session.plugged_at)}; hệ thống đang khởi động cấp điện.` : "Bạn có thể cắm ngay để bắt đầu sạc; nếu chưa thao tác, hệ thống sẽ tự giả lập cắm khi lịch bắt đầu."
      : full ? `Pin đạt 100% lúc ${formatDateTime(session.charging_completed_at)}. Phí giữ trụ hiện tại ${formatNumber(summary?.idle_fee, " đ")}.`
        : stopped ? "Lịch/yêu cầu đã kết thúc; hãy rút đầu nối để trả trụ."
          : reached ? `Mốc yêu cầu ${session.target_soc}% đã đạt lúc ${formatDateTime(session.target_reached_at)}; hệ thống vẫn tiếp tục cấp điện.`
            : summary?.estimated_completion_at ? `Dự kiến pin đầy 100% lúc ${formatDateTime(summary.estimated_completion_at)}.` : ""}</p>
    <div className="form-actions">
      {waiting && !plugged && <button className="button button-primary" disabled={Boolean(busy)} onClick={() => onPlug(session)}>{busy === `plug:${session.id}` ? "Đang cắm…" : "Cắm sạc"}</button>}
      {(!waiting || plugged) && <button className="button button-danger" disabled={Boolean(busy)} onClick={() => onUnplug(session)}>{busy === `unplug:${session.id}` ? "Đang rút…" : "Rút sạc và trả trụ"}</button>}
    </div>
  </section>;
}

function Metric({ label, value }) { return <article className="card metric-card"><span className="metric-label">{label}</span><div className="metric-value">{value}</div></article>; }

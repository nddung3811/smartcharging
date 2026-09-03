"use client";

import Image from "next/image";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { LoadingBlock } from "@/components/AsyncState";
import { NavIcon } from "@/components/Icons";
import { ScheduleCard } from "@/components/ScheduleCard";
import { StatusBadge } from "@/components/StatusBadge";
import { api } from "@/lib/api/domain";
import { partitionChargingSchedules, sessionDurationMinutes } from "@/lib/charging-page";
import { resolveSessionEquipment } from "@/lib/charging-session";
import { formatDateTime, formatNumber } from "@/lib/format";
import { publicEquipmentName, vehicleImage } from "@/lib/vehicle-image";

const TABS = [["current", "Hiện tại"], ["schedule", "Lịch sạc"], ["history", "Lịch sử"]];

export default function ChargingPage() {
  const [data, setData] = useState(null);
  const [summaries, setSummaries] = useState({});
  const [activeTab, setActiveTab] = useState("current");
  const [selectedVehicleId, setSelectedVehicleId] = useState("");
  const [dismissedNoShows, setDismissedNoShows] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [historyDetail, setHistoryDetail] = useState(null);
  const planTriggerRef = useRef(null);

  const load = useCallback(async () => {
    try {
      const [sessions, history, schedules, vehicles] = await Promise.all([
        api.mySessions(), api.mySessionHistory(), api.mySchedules(), api.vehicles(),
      ]);
      const stationIds = [...new Set([...sessions, ...history, ...schedules].map((item) => item.station_id).filter(Boolean))];
      const stations = await Promise.all(stationIds.map((id) => api.station(id).catch(() => null)));
      setData({ sessions, history, schedules, vehicles, stations: stations.filter(Boolean) });
      const resolved = await Promise.all(sessions.map(async (session) => {
        try { return [session.id, await api.sessionSummary(session.id)]; }
        catch { return [session.id, null]; }
      }));
      setSummaries(Object.fromEntries(resolved));
      setError("");
      const stored = localStorage.getItem("smartcharging:selected-vehicle") || "";
      const valid = vehicles.some((vehicle) => vehicle.id === stored);
      setSelectedVehicleId((current) => current || (valid ? stored : vehicles[0]?.id || ""));
    } catch (loadError) { setError(loadError.message); }
  }, []);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const selected = (event) => setSelectedVehicleId(event.detail?.vehicleId || "");
    window.addEventListener("smartcharging:vehicle-selected", selected);
    return () => window.removeEventListener("smartcharging:vehicle-selected", selected);
  }, []);
  useEffect(() => {
    try { setDismissedNoShows(JSON.parse(sessionStorage.getItem("smartcharging:dismissed-no-shows") || "[]")); }
    catch { setDismissedNoShows([]); }
  }, []);
  useEffect(() => {
    if (!historyDetail) return undefined;
    const closeOnEscape = (event) => event.key === "Escape" && setHistoryDetail(null);
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [historyDetail]);
  useEffect(() => {
    if (!data?.sessions.length) return undefined;
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [data?.sessions.length, load]);

  const vehicleById = useMemo(() => Object.fromEntries((data?.vehicles || []).map((item) => [item.id, item])), [data?.vehicles]);
  const selectedVehicle = vehicleById[selectedVehicleId] || data?.vehicles?.[0] || null;
  const selectedSessions = (data?.sessions || []).filter((session) => !selectedVehicle?.id || session.vehicle_id === selectedVehicle.id);
  const scheduleGroups = useMemo(() => partitionChargingSchedules(data?.schedules, data?.sessions), [data?.schedules, data?.sessions]);
  const visibleNoShows = scheduleGroups.noShowNotices.filter((item) => !dismissedNoShows.includes(item.id));

  async function plugSession(session) {
    setBusy(`plug:${session.id}`); setError("");
    try { await api.plugScheduledSession(session.id); await load(); }
    catch (actionError) { setError(actionError.message); }
    finally { setBusy(""); }
  }
  async function unplugSession(session) {
    setBusy(`unplug:${session.id}`); setError("");
    try { await api.unplugSession(session.id, { event_id: crypto.randomUUID(), occurred_at: new Date().toISOString() }); await load(); }
    catch (actionError) { setError(actionError.message); }
    finally { setBusy(""); }
  }
  async function extendScheduleHold(schedule, minutes) {
    setBusy(`extend:${schedule.id}`); setError("");
    try {
      const quote = await api.quoteScheduleHoldExtension(schedule.id, minutes);
      const accepted = window.confirm(`Giữ thêm ${quote.minutes} phút đến ${formatDateTime(quote.extended_hold_until)} với phí dự kiến ${formatNumber(quote.fee_vnd, " đ")}?`);
      if (!accepted) return;
      await api.extendScheduleHold(schedule.id, { minutes: quote.minutes, idempotency_key: crypto.randomUUID(), accepted_fee_vnd: quote.fee_vnd, accept_fee: true });
      await load();
    } catch (actionError) { setError(actionError.message); }
    finally { setBusy(""); }
  }
  function startPlanning() { localStorage.setItem("smartcharging:resume-charging-request-form", "1"); }

  if (!data) return <LoadingBlock />;
  return <div className="mobile-charging-page">
    <header className="page-header charging-page-heading"><div><span className="page-kicker">SẠC ĐIỆN</span><h1>Quá trình sạc</h1><p>Theo dõi và quản lý quá trình sạc</p></div><button type="button" className="charging-refresh" onClick={load} aria-label="Làm mới dữ liệu sạc">↻</button></header>
    <div className="charging-tabs" role="tablist" aria-label="Thông tin sạc">{TABS.map(([value, label]) => <button key={value} type="button" role="tab" aria-selected={activeTab === value} className={activeTab === value ? "active" : ""} onClick={() => setActiveTab(value)}>{label}</button>)}</div>
    <VehicleContext vehicle={selectedVehicle} session={selectedSessions[0]} onChange={() => window.dispatchEvent(new Event("smartcharging:open-vehicle-picker"))} />
    {error && <div className="alert alert-error" role="alert">{error}</div>}
    <div role="tabpanel" aria-label={TABS.find(([value]) => value === activeTab)?.[1]}>
      {activeTab === "current" && <CurrentTab sessions={selectedSessions} schedules={data.schedules} stations={data.stations} vehicleById={vehicleById} summaries={summaries} busy={busy} onPlug={plugSession} onUnplug={unplugSession} onPlan={startPlanning} planTriggerRef={planTriggerRef} />}
      {activeTab === "schedule" && <ScheduleTab groups={scheduleGroups} notices={visibleNoShows} stations={data.stations} busy={busy} onExtendHold={extendScheduleHold} onCurrent={() => setActiveTab("current")} onDismiss={(id) => setDismissedNoShows((items) => { const next = [...items, id]; sessionStorage.setItem("smartcharging:dismissed-no-shows", JSON.stringify(next)); return next; })} onPlan={startPlanning} />}
      {activeTab === "history" && <HistoryTab history={data.history.filter((session) => !selectedVehicle?.id || session.vehicle_id === selectedVehicle.id)} stations={data.stations} onOpen={setHistoryDetail} />}
    </div>
    {historyDetail && <SessionHistoryDialog session={historyDetail} vehicle={vehicleById[historyDetail.vehicle_id]} equipment={resolveSessionEquipment(historyDetail, data.stations)} onClose={() => setHistoryDetail(null)} />}
  </div>;
}

function VehicleContext({ vehicle, session, onChange }) {
  const soc = session?.current_soc ?? vehicle?.current_soc;
  return <section className="charging-vehicle-context" aria-label="Xe đang dùng"><div><small>Xe đang dùng</small><Image src={vehicleImage(vehicle)} alt="" width={100} height={58} /></div><span><strong>{vehicle?.vehicle_model?.display_name || "Chưa chọn xe"}</strong><small>{soc == null ? "Chưa cập nhật pin" : `● ${formatNumber(soc, "%")}`}{vehicle?.license_plate ? ` · ${vehicle.license_plate}` : ""}</small></span><button type="button" onClick={onChange}>Đổi xe <NavIcon name="chevron-right" /></button></section>;
}

function CurrentTab({ sessions, schedules, stations, vehicleById, summaries, busy, onPlug, onUnplug, onPlan, planTriggerRef }) {
  if (!sessions.length) return <section className="charging-empty-state"><span aria-hidden="true"><NavIcon name="bolt" /></span><h2>Chưa có phiên sạc đang diễn ra</h2><p>Khi xe bắt đầu sạc, trạng thái pin và chi phí tạm tính sẽ cập nhật tại đây.</p><div><Link className="button button-primary" href="/dashboard">Tìm trạm</Link><Link ref={planTriggerRef} className="button button-secondary" href="/dashboard" onClick={onPlan}>Lập kế hoạch</Link></div></section>;
  return <div className="charging-current-list">{sessions.map((session) => <SessionCard key={session.id} session={session} schedule={schedules.find((item) => item.id === session.schedule_id)} vehicle={vehicleById[session.vehicle_id]} equipment={resolveSessionEquipment(session, stations)} summary={summaries[session.id]} busy={busy} onPlug={onPlug} onUnplug={onUnplug} />)}</div>;
}

function SessionCard({ session, schedule, vehicle, equipment, summary, busy, onPlug, onUnplug }) {
  const waiting = session.status === "starting";
  const plugged = Boolean(session.plugged_at);
  const full = session.status === "charge_finished";
  const stopped = ["stopped", "failed"].includes(session.status);
  const reached = Number(session.current_soc) >= Number(session.target_soc);
  const start = session.started_at || session.plugged_at;
  const elapsed = start ? Math.max(0, Math.round((Date.now() - new Date(start).getTime()) / 60_000)) : null;
  const remaining = summary?.estimated_completion_at ? Math.max(0, Math.round((new Date(summary.estimated_completion_at).getTime() - Date.now()) / 60_000)) : null;
  const liveState = waiting ? (plugged ? "Đã cắm · chờ đến giờ sạc" : "Đã xác nhận · chưa cắm sạc") : full ? "Đã sạc xong · chờ rút" : stopped ? "Đã dừng cấp điện · chờ trả trụ" : reached ? "Đã đạt mức yêu cầu" : "Đang sạc";
  return <><section className="charging-live-card" aria-label={`Phiên sạc ${vehicle?.vehicle_model?.display_name || "xe điện"}`}><header><StatusBadge status={session.status} /><span>● LIVE</span></header><h2>{vehicle?.vehicle_model?.display_name || "Xe điện"}</h2><p>{equipment.stationName}{equipment.chargerPowerKw == null ? "" : ` · ${formatNumber(equipment.chargerPowerKw, " kW")}`}</p><strong className="charging-live-soc">{formatNumber(session.current_soc, "%")}</strong><div className="charging-live-progress" role="progressbar" aria-label="Mức pin hiện tại" aria-valuemin="0" aria-valuemax="100" aria-valuenow={Number(session.current_soc || 0)}><i style={{ width: `${Math.min(Number(session.current_soc || 0), 100)}%` }} /></div><small className="charging-live-guidance">{liveState}{session.target_soc == null ? "" : ` · Mục tiêu ${formatNumber(session.target_soc, "%")}`}{remaining == null ? "" : ` · Còn khoảng ${remaining} phút`}</small><div className="charging-live-metrics"><span><small>Đã nạp</small><strong>{formatNumber(session.delivered_energy_kwh, " kWh")}</strong></span><span><small>Công suất hiện tại</small><strong>{formatNumber(session.current_power_kw, " kW")}</strong></span><span><small>Thời gian</small><strong>{elapsed == null ? "—" : `${elapsed} phút`}</strong></span><span><small>Tạm tính</small><strong>{formatNumber(summary?.estimated_current_total, " đ")}</strong></span></div><div className="charging-live-actions">{waiting && !plugged && <button className="button button-primary" disabled={Boolean(busy)} onClick={() => onPlug(session)}>{busy === `plug:${session.id}` ? "Đang cắm…" : "Cắm sạc"}</button>}{(!waiting || plugged) && <button className="button charging-stop-button" disabled={Boolean(busy)} onClick={() => onUnplug(session)}>{busy === `unplug:${session.id}` ? "Đang kết thúc…" : "Kết thúc phiên sạc"}</button>}</div></section>{schedule && <details className="charging-plan-accordion"><summary><span><strong>Kế hoạch ban đầu</strong><small>Xem thông tin kế hoạch sạc</small></span><NavIcon name="chevron-right" /></summary><SchedulePlanSummary schedule={schedule} /></details>}<section className="charging-current-station"><small>Trạm sạc hiện tại</small><strong>{equipment.stationName}</strong><span>{publicEquipmentName(equipment.chargerName)}{equipment.chargerPowerKw == null ? "" : ` · ${formatNumber(equipment.chargerPowerKw, " kW")}`}</span></section></>;
}

function SchedulePlanSummary({ schedule }) { return <div className="charging-plan-summary"><span><small>Bắt đầu dự kiến</small><strong>{formatDateTime(schedule.planned_start_time)}</strong></span><span><small>Kết thúc dự kiến</small><strong>{formatDateTime(schedule.planned_end_time)}</strong></span><span><small>Chi phí dự kiến</small><strong>{formatNumber(schedule.expected_cost, " đ")}</strong></span></div>; }

function ScheduleTab({ groups, notices, stations, busy, onExtendHold, onCurrent, onDismiss, onPlan }) {
  const stationById = Object.fromEntries(stations.map((station) => [station.id, station]));
  const hasSchedules = groups.upcoming.length || groups.activeWithSession.length || groups.activeWithoutSession.length;
  return <div className="charging-schedule-tab">{groups.upcoming.length > 0 && <section><h2 className="charging-section-title">LỊCH SẮP TỚI</h2><div className="charging-schedule-list">{groups.upcoming.map((schedule) => <ScheduleCard key={schedule.id} schedule={schedule} station={stationById[schedule.station_id]} busy={busy === `extend:${schedule.id}`} onExtendHold={onExtendHold} />)}</div></section>}{(groups.activeWithSession.length > 0 || groups.activeWithoutSession.length > 0) && <section><h2 className="charging-section-title">ĐANG DIỄN RA</h2>{groups.activeWithSession.length > 0 && <button type="button" className="charging-active-bridge" onClick={onCurrent}><span aria-hidden="true"><NavIcon name="bolt" /></span><strong>Phiên sạc đang diễn ra<small>Xem chi tiết tại tab “Hiện tại”</small></strong><NavIcon name="chevron-right" /></button>}{groups.activeWithoutSession.map((schedule) => <ScheduleCard key={schedule.id} schedule={schedule} station={stationById[schedule.station_id]} compact />)}</section>}{notices.length > 0 && <section><h2 className="charging-section-title">THÔNG BÁO</h2>{notices.map((schedule) => <div className="charging-no-show-notice" key={schedule.id}><span aria-hidden="true">△</span><p>Lịch tại {stationById[schedule.station_id]?.name || "trạm đã chọn"} đã được giải phóng do không check-in đúng hạn.<small>Thông báo này tự động ẩn sau 24 giờ.</small></p><button type="button" onClick={() => onDismiss(schedule.id)} aria-label="Ẩn thông báo">×</button></div>)}</section>}{!hasSchedules && <section className="charging-empty-state"><span aria-hidden="true"><NavIcon name="calendar" /></span><h2>Chưa có lịch sạc sắp tới</h2><p>Lập kế hoạch để hệ thống tìm trạm và khung giờ phù hợp.</p><Link className="button button-primary" href="/dashboard" onClick={onPlan}>Lập kế hoạch sạc</Link></section>}</div>;
}

function HistoryTab({ history, stations, onOpen }) { return <section className="charging-history-section"><div className="charging-history-heading"><h2 className="charging-section-title">LỊCH SỬ SẠC THỰC TẾ</h2><small>{history.length} phiên</small></div>{!history.length ? <div className="charging-empty-state"><span aria-hidden="true"><NavIcon name="check" /></span><h2>Chưa có phiên sạc đã hoàn tất</h2><p>Kết quả thực tế xuất hiện sau khi xe được rút khỏi trụ.</p></div> : <div className="charging-history-list">{history.map((session) => <SessionHistoryCard key={session.id} session={session} equipment={resolveSessionEquipment(session, stations)} onOpen={() => onOpen(session)} />)}</div>}</section>; }

function SessionHistoryCard({ session, equipment, onOpen }) {
  const actualTotal = session.actual_cost ?? session.total_amount;
  const duration = sessionDurationMinutes(session);
  const date = new Date(session.started_at || session.plugged_at);
  return <button type="button" className="charging-history-card" onClick={onOpen}><span className="charging-history-day"><StatusBadge status="completed" /><strong>{Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat("vi-VN", { day: "2-digit", month: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(date)}</strong><small>{Number.isNaN(date.getTime()) ? "" : new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(date)}</small></span><span className="charging-history-main"><strong>{equipment.stationName}</strong><small>{publicEquipmentName(equipment.chargerName)}{equipment.chargerPowerKw == null ? "" : ` · ${formatNumber(equipment.chargerPowerKw, " kW")}`}</small><span>{formatNumber(session.delivered_energy_kwh, " kWh")} · {duration == null ? "—" : `${duration} phút`}</span></span><span className="charging-history-cost"><strong>{formatNumber(actualTotal, " đ")}</strong><small>Tổng chi phí thực tế</small></span><NavIcon name="chevron-right" /></button>;
}

function SessionHistoryDialog({ session, vehicle, equipment, onClose }) {
  const finalSoc = session.end_soc ?? session.current_soc;
  const actualTotal = session.actual_cost ?? session.total_amount;
  return <div className="charging-history-modal" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}><section className="charging-history-dialog" role="dialog" aria-modal="true" aria-labelledby="charging-history-title"><header><div><span className="overline">CHI TIẾT PHIÊN SẠC</span><h2 id="charging-history-title">{vehicle?.vehicle_model?.display_name || "Xe điện"}</h2><small>{vehicle?.license_plate || "Chưa có biển số"}</small></div><button type="button" className="vehicle-picker-close" onClick={onClose} aria-label="Đóng"><NavIcon name="close" /></button></header><div className="charging-history-dialog-status"><StatusBadge status="completed" /><strong>{equipment.stationName}</strong><span>{publicEquipmentName(equipment.chargerName)}{equipment.chargerPowerKw == null ? "" : ` · tối đa ${formatNumber(equipment.chargerPowerKw, " kW")}`}</span></div><div className="charging-history-dialog-grid"><span><small>SoC bắt đầu</small><strong>{formatNumber(session.start_soc, "%")}</strong></span><span><small>SoC kết thúc</small><strong>{formatNumber(finalSoc, "%")}</strong></span><span><small>Điện năng đã nạp</small><strong>{formatNumber(session.delivered_energy_kwh, " kWh")}</strong></span><span><small>Tiền điện</small><strong>{formatNumber(session.energy_fee, " đ")}</strong></span><span><small>Phí giữ trụ</small><strong>{formatNumber(session.idle_fee, " đ")}</strong></span><span className="is-total"><small>Tổng chi phí thực tế</small><strong>{formatNumber(actualTotal, " đ")}</strong></span></div><div className="charging-history-dialog-time"><span><small>Bắt đầu</small><strong>{formatDateTime(session.started_at || session.plugged_at)}</strong></span><span><small>Kết thúc</small><strong>{formatDateTime(session.ended_at || session.unplugged_at)}</strong></span></div></section></div>;
}

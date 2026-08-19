"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { MapPicker } from "@/components/MapPicker";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";
import { useAuth } from "@/components/providers/AuthProvider";
import { api } from "@/lib/api/domain";
import { resolveSessionEquipment, VISIBLE_SESSION_STATUSES } from "@/lib/charging-session";
import { formatDateTime, formatNumber } from "@/lib/format";

export default function ResidentMapPage() {
  const { user } = useAuth();
  const [stations, setStations] = useState(null);
  const [nearby, setNearby] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [vehicles, setVehicles] = useState([]);
  const [location, setLocation] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [proposal, setProposal] = useState(null);
  const [nearbyOpen, setNearbyOpen] = useState(false);
  const [agentStationIds, setAgentStationIds] = useState([]);
  const [sheetExpanded, setSheetExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sheetTouchStart = useRef(null);
  const radius = Math.min(10, Number(user?.max_search_radius_km || 10));

  const load = useCallback(async () => {
    try {
      const [stationItems, sessionItems, vehicleItems] = await Promise.all([
        api.stations(), api.mySessions(), api.vehicles(),
      ]);
      setStations(stationItems);
      setSessions(sessionItems);
      setVehicles(vehicleItems);
      setError("");
    } catch (loadError) {
      setError(loadError.message);
      setStations((current) => current || []);
    }
  }, []);

  useEffect(() => {
    try {
      const stored = JSON.parse(localStorage.getItem("smartcharging:last-location") || "null");
      if (stored?.latitude != null && stored?.longitude != null) setLocation(stored);
      const storedProposal = JSON.parse(localStorage.getItem("smartcharging:selected-schedule") || "null");
      const storedStations = JSON.parse(localStorage.getItem("smartcharging:agent-stations") || "null");
      if (storedStations?.stationIds) {
        setAgentStationIds(storedStations.stationIds);
        if (storedStations.focusId) setSelectedId(storedStations.focusId);
      }
      if (storedProposal?.status === "proposed" && new Date(storedProposal.planned_end_time) > new Date()) {
        setProposal(storedProposal);
        setSelectedId(null);
      } else {
        localStorage.removeItem("smartcharging:selected-schedule");
        const proposalId = new URLSearchParams(window.location.search).get("proposal");
        if (proposalId) api.mySchedules().then((items) => {
          const schedule = items.find((item) => item.id === proposalId);
          if (schedule?.status === "proposed" && new Date(schedule.planned_end_time) > new Date()) {
            setProposal(schedule); setSelectedId(null);
          }
        }).catch(() => {});
      }
    } catch {
      // Invalid client cache is ignored.
    }
    load();
    const timer = setInterval(load, 10000);
    const proposalHandler = (event) => {
      const schedule = event.detail?.schedule;
      if (!schedule) {
        setProposal(null);
        setSelectedId(null);
        return;
      }
      setProposal(schedule);
      setAgentStationIds([]);
      setSheetExpanded(false);
      setSelectedId(null);
    };
    const locationHandler = (event) => setLocation(event.detail);
    const stationHandler = (event) => {
      setProposal(null);
      setAgentStationIds(event.detail?.stationIds || []);
      setSheetExpanded(false);
      setNearbyOpen(false);
      if (event.detail?.focusId) {
        setSelectedId(event.detail.focusId);
        setNearbyOpen(false);
      } else if (!(event.detail?.stationIds || []).length) {
        setSelectedId(null);
      }
    };
    window.addEventListener("smartcharging:schedule-selected", proposalHandler);
    window.addEventListener("smartcharging:location-updated", locationHandler);
    window.addEventListener("smartcharging:stations-highlighted", stationHandler);
    return () => {
      clearInterval(timer);
      window.removeEventListener("smartcharging:schedule-selected", proposalHandler);
      window.removeEventListener("smartcharging:location-updated", locationHandler);
      window.removeEventListener("smartcharging:stations-highlighted", stationHandler);
    };
  }, [load]);

  useEffect(() => {
    if (!location) { setNearby([]); return; }
    api.nearbyStations(location.latitude, location.longitude, radius).then(setNearby).catch(() => setNearby([]));
  }, [location, radius]);

  const mergedStations = useMemo(() => (stations || []).map((station) => ({
    ...station,
    ...(nearby.find((item) => item.id === station.id) || {}),
  })), [nearby, stations]);
  const selected = mergedStations.find((station) => station.id === selectedId) || null;
  const recommendations = useMemo(() => {
    const items = proposal?.optimization_reason?.station_recommendations || [];
    return [...items].sort((left, right) => {
      const rankDifference = Number(left.suitability_rank || Number.MAX_SAFE_INTEGER)
        - Number(right.suitability_rank || Number.MAX_SAFE_INTEGER);
      if (rankDifference) return rankDifference;
      const preferredDifference = Number(right.station_id === user?.preferred_station_id)
        - Number(left.station_id === user?.preferred_station_id);
      if (preferredDifference) return preferredDifference;
      const durationDifference = Number(left.route_duration_minutes ?? Number.MAX_SAFE_INTEGER)
        - Number(right.route_duration_minutes ?? Number.MAX_SAFE_INTEGER);
      if (durationDifference) return durationDifference;
      return Number(left.operator_energy_cost || 0) - Number(right.operator_energy_cost || 0);
    });
  }, [proposal, user?.preferred_station_id]);
  const nearbyStations = useMemo(
    () => [...nearby].sort((left, right) => Number(left.route_distance_km ?? Number.MAX_SAFE_INTEGER) - Number(right.route_distance_km ?? Number.MAX_SAFE_INTEGER)),
    [nearby],
  );
  const agentStations = useMemo(
    () => agentStationIds
      .map((id) => mergedStations.find((station) => station.id === id))
      .filter(Boolean),
    [agentStationIds, mergedStations],
  );
  const highlightedIds = [...new Set([...recommendations.map((item) => item.station_id), ...agentStationIds])];
  const selectedRecommendation = recommendations.find((item) => item.station_id === selectedId);
  const connectors = selected?.chargers?.flatMap((charger) => charger.connectors || []) || [];
  const available = connectors.filter((connector) => connector.status === "available").length;
  const maxPower = Math.max(0, ...(selected?.chargers || []).map((charger) => Number(charger.max_power_kw || 0)));
  const activeSessions = sessions.filter((session) => VISIBLE_SESSION_STATUSES.has(session.status));

  function updateLocation(point) {
    const value = { latitude: point.lat, longitude: point.lon, accuracy_m: 0, observed_at: new Date().toISOString() };
    setLocation(value);
    localStorage.setItem("smartcharging:last-location", JSON.stringify(value));
    window.dispatchEvent(new CustomEvent("smartcharging:location-updated", { detail: value }));
  }

  async function confirmProposal() {
    if (!proposal || !selectedId) return;
    setBusy(true); setError("");
    try {
      await api.confirmSchedule(proposal.id, selectedId);
      setProposal(null);
      setAgentStationIds([]);
      setSelectedId(null);
      localStorage.removeItem("smartcharging:selected-schedule");
      localStorage.removeItem("smartcharging:agent-stations");
      await load();
    } catch (actionError) {
      setError(actionError.message);
    } finally {
      setBusy(false);
    }
  }

  async function cancelProposal() {
    if (!proposal?.request_id) return;
    setBusy(true); setError("");
    try {
      await api.cancelRequest(proposal.request_id);
      setProposal(null);
      setSelectedId(null);
      localStorage.removeItem("smartcharging:selected-schedule");
      window.history.replaceState({}, "", "/dashboard");
      await load();
    } catch (actionError) {
      setError(actionError.message);
    } finally {
      setBusy(false);
    }
  }

  function closeRecommendationMode() {
    setProposal(null);
    setAgentStationIds([]);
    setSelectedId(null);
    setSheetExpanded(false);
    localStorage.removeItem("smartcharging:selected-schedule");
    localStorage.removeItem("smartcharging:agent-stations");
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", {
      detail: { stationIds: [], focusId: null },
    }));
    window.history.replaceState({}, "", "/dashboard");
  }

  function startSheetDrag(event) {
    sheetTouchStart.current = event.touches?.[0]?.clientY ?? null;
  }

  function finishSheetDrag(event) {
    const start = sheetTouchStart.current;
    const end = event.changedTouches?.[0]?.clientY;
    sheetTouchStart.current = null;
    if (start == null || end == null) return;
    if (start - end > 35) setSheetExpanded(true);
    if (end - start > 35) setSheetExpanded(false);
  }

  if (stations === null) return <LoadingBlock label="Đang tải mạng lưới trạm sạc…" />;
  return (
    <div className="resident-map-page">
      {error && <div className="alert alert-error resident-map-error">{error}</div>}

      <div className="resident-map-layout">
        <section className="resident-map-canvas">
          <MapPicker
            latitude={location?.latitude}
            longitude={location?.longitude}
            onChange={updateLocation}
            onStationSelect={(station) => { setSelectedId(station.id); setNearbyOpen(false); }}
            stations={mergedStations}
            editable={false}
            showLocate
            selectedStationId={selectedId}
            highlightedStationIds={highlightedIds}
            routeOrigin={location}
            routeDestination={selected ? { latitude: selected.latitude, longitude: selected.longitude } : null}
          />
          {activeSessions.length > 0 && <div className="charge-status-stack">{activeSessions.map((session) => {
            const vehicle = vehicles.find((item) => item.id === session.vehicle_id);
            const equipment = resolveSessionEquipment(session, mergedStations);
            const soc = Math.max(0, Math.min(100, Number(session.current_soc || 0)));
            return <Link key={session.id} href="/dashboard/charging" className="charge-status-orb" style={{ "--charge-soc": `${soc * 3.6}deg` }} aria-label={`${vehicle?.vehicle_model?.display_name || "Xe"}, pin ${soc}%`}><span className="charge-status-orb-core">⚡</span><span className="charge-status-popover"><strong>{vehicle?.vehicle_model?.display_name || "Xe của bạn"}</strong><small>{vehicle?.license_plate || "Chưa có biển số"}</small><span>{equipment.stationName}</span><span>{equipment.chargerName}{equipment.chargerPowerKw == null ? "" : ` · ${formatNumber(equipment.chargerPowerKw, " kW")}`}</span><span>Pin {formatNumber(session.current_soc, "%")} · {formatNumber(session.current_power_kw, " kW")}</span><span>{session.status === "charging" ? "Đang sạc" : "Đang giữ cổng"}</span></span></Link>;
          })}</div>}
          <div className="map-legend"><span><i className="legend-dot available" />Có cổng trống</span><span><i className="legend-dot full" />Đang bận</span>{recommendations.length > 0 && <span><i className="legend-ring" />AI đề xuất</span>}</div>
          {selected && <StationDetail station={selected} available={available} total={connectors.length} maxPower={maxPower} preferred={selected.id === user?.preferred_station_id} route={selectedRecommendation || selected} canConfirm={Boolean(proposal && selectedRecommendation)} busy={busy} onConfirm={confirmProposal} onClose={() => setSelectedId(null)} />}
          <div className={`map-overlay-stack${sheetExpanded ? " sheet-expanded" : ""}`}>
            {proposal && <section className="proposal-panel map-corner-popup recommendation-sheet" onTouchStart={startSheetDrag} onTouchEnd={finishSheetDrag}><button type="button" className="sheet-drag-handle" aria-label={sheetExpanded ? "Thu gọn danh sách" : "Mở rộng danh sách"} onClick={() => setSheetExpanded((value) => !value)} /><div className="proposal-heading"><span>Đề xuất của trợ lý</span><button type="button" aria-label="Đóng đề xuất" onClick={closeRecommendationMode}>×</button></div><p>Chọn một trạm để xem chi tiết và xác nhận ngay trên thẻ thông tin trạm.</p>{recommendations.map((item, index) => <button type="button" className={`proposal-station${item.station_id === selectedId ? " active" : ""}`} key={item.station_id} onClick={() => setSelectedId(item.station_id)}><span><strong>{index + 1}. {item.station_name}</strong><small>{item.charger_name || item.charger_code || "Trụ sạc"} · {formatNumber(item.charger_max_power_kw || item.max_planned_power_kw, " kW")}</small><small>{item.route_distance_km == null ? "Chưa có tuyến đường" : `${formatNumber(item.route_distance_km, " km")} · ${formatNumber(item.route_duration_minutes, " phút")}`}</small></span><strong>{formatNumber(item.user_energy_fee, " đ")}</strong></button>)}<button className="button button-danger button-full cancel-proposal" type="button" disabled={busy} onClick={cancelProposal}>{busy ? "Đang hủy…" : "Hủy đề xuất"}</button></section>}

            {!proposal && agentStations.length > 0 && <section className="station-list map-corner-popup recommendation-sheet" onTouchStart={startSheetDrag} onTouchEnd={finishSheetDrag}><button type="button" className="sheet-drag-handle" aria-label={sheetExpanded ? "Thu gọn danh sách" : "Mở rộng danh sách"} onClick={() => setSheetExpanded((value) => !value)} /><div className="station-list-heading"><h2>Trạm trợ lý đề xuất</h2><span><small>{agentStations.length} trạm</small><button type="button" className="map-popup-close" aria-label="Đóng danh sách đề xuất" onClick={closeRecommendationMode}>×</button></span></div>{agentStations.map((station, index) => { const ports = (station.chargers || []).flatMap((charger) => charger.connectors || []); const free = ports.filter((connector) => connector.status === "available").length; const stationMaxPower = Math.max(0, ...(station.chargers || []).map((charger) => Number(charger.max_power_kw || 0))); return <button type="button" key={station.id} className={`station-list-item${station.id === selectedId ? " active" : ""}`} onClick={() => setSelectedId(station.id)}><span className={`station-availability${free ? "" : " full"}`}>{index + 1}</span><span><strong>{station.name}</strong><small>{formatNumber(stationMaxPower, " kW")} · {station.route_distance_km == null ? "Chưa có tuyến đường" : `${formatNumber(station.route_distance_km, " km")} · ${formatNumber(station.route_duration_minutes, " phút")}`}</small></span><span>{free}/{ports.length}</span></button>; })}</section>}

            {nearbyOpen ? <section className="station-list map-corner-popup"><div className="station-list-heading"><h2>Trạm gần bạn</h2><span><small>{nearbyStations.length} trạm</small><button type="button" className="map-popup-close" aria-label="Đóng danh sách trạm gần bạn" onClick={() => setNearbyOpen(false)}>×</button></span></div>{!location && <div className="station-list-empty">Đang chờ quyền truy cập vị trí…</div>}{location && nearbyStations.length === 0 && <div className="station-list-empty">Không có trạm trong bán kính {radius} km.</div>}{nearbyStations.map((station) => { const ports = (station.chargers || []).flatMap((charger) => charger.connectors || []); const free = ports.filter((connector) => connector.status === "available").length; return <button type="button" key={station.id} className={`station-list-item${station.id === selectedId ? " active" : ""}`} onClick={() => { setSelectedId(station.id); setNearbyOpen(false); }}><span className={`station-availability${free ? "" : " full"}`}>{free}</span><span><strong>{station.name}</strong><small>{`${formatNumber(station.route_distance_km, " km")} · ${formatNumber(station.route_duration_minutes, " phút")}`}</small></span><span>{free}/{ports.length}</span></button>; })}</section> : <button type="button" className="map-nearby-toggle" onClick={() => setNearbyOpen(true)}>Trạm gần bạn · {nearbyStations.length}</button>}
          </div>
        </section>
      </div>
    </div>
  );
}

function StationDetail({ station, available, total, maxPower, preferred, route, canConfirm, busy, onConfirm, onClose }) {
  const statusLabel = station.status === "active" ? "Đang hoạt động" : station.status;
  return <section className="station-detail-card station-detail-popup"><button type="button" className="station-popup-close" aria-label="Đóng chi tiết trạm" onClick={onClose}>×</button><div className="station-detail-top"><div><span className="page-kicker">{preferred ? "Trạm ưu tiên" : "Chi tiết trạm"}</span><h2>{station.name}</h2><p>{station.address || "Chưa cập nhật địa chỉ"}</p></div><StatusBadge status={station.status} /></div><div className="station-live-grid"><div><small>Cổng trống</small><strong className={available ? "good" : "bad"}>{available}/{total}</strong></div><div><small>Công suất tối đa</small><strong>{formatNumber(maxPower, " kW")}</strong></div><div><small>Khoảng cách</small><strong>{route?.route_distance_km == null ? "—" : formatNumber(route.route_distance_km, " km")}</strong></div><div><small>Thời gian đi</small><strong>{route?.route_duration_minutes == null ? "—" : formatNumber(route.route_duration_minutes, " phút")}</strong></div></div><div className="station-status-line"><span className={`live-dot${available ? "" : " busy"}`} />{statusLabel} · Cập nhật {formatDateTime(station.updated_at)}</div>{canConfirm && <button className="button button-primary button-full confirm-station" type="button" disabled={busy} onClick={onConfirm}>{busy ? "Đang xác nhận…" : "Xác nhận sạc tại trạm này"}</button>}</section>;
}

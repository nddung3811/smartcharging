"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { MapPicker } from "@/components/MapPicker";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";
import { useAuth } from "@/components/providers/AuthProvider";
import { api } from "@/lib/api/domain";
import { formatDateTime, formatNumber } from "@/lib/format";
import { isProposalActive, publicEquipmentName, routingSourceLabel, verificationLabel } from "@/lib/vehicle-image";

export default function ResidentMapPage() {
  const router = useRouter();
  const { user } = useAuth();
  const [stations, setStations] = useState(null);
  const [nearby, setNearby] = useState([]);
  const [location, setLocation] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [proposal, setProposal] = useState(null);
  const [nearbyOpen, setNearbyOpen] = useState(false);
  const [agentStationIds, setAgentStationIds] = useState([]);
  const [verifiedOffers, setVerifiedOffers] = useState([]);
  const [offerConversationId, setOfferConversationId] = useState(null);
  const [sheetExpanded, setSheetExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sheetTouchStart = useRef(null);
  const radius = Math.min(10, Number(user?.max_search_radius_km || 10));

  const load = useCallback(async () => {
    try {
      const stationItems = await api.stations();
      setStations(stationItems);
      setError("");
    } catch (loadError) {
      setError(loadError.message);
      setStations((current) => current || []);
    }
  }, []);

  useEffect(() => {
    try {
      const storedProposal = JSON.parse(localStorage.getItem("smartcharging:selected-schedule") || "null");
      const storedStations = JSON.parse(localStorage.getItem("smartcharging:agent-stations") || "null");
      if (storedStations?.stationIds) {
        setAgentStationIds(storedStations.stationIds);
        setVerifiedOffers(storedStations.verifiedOffers || []);
        setOfferConversationId(storedStations.conversationId || null);
        if (storedStations.focusId) setSelectedId(storedStations.focusId);
      }
      if (isProposalActive(storedProposal)) {
        setProposal(storedProposal);
        setSelectedId(null);
      } else {
        localStorage.removeItem("smartcharging:selected-schedule");
        const proposalId = new URLSearchParams(window.location.search).get("proposal");
        if (proposalId) api.mySchedules().then((items) => {
          const schedule = items.find((item) => item.id === proposalId);
          if (isProposalActive(schedule)) {
            setProposal(schedule); setSelectedId(null);
          }
        }).catch(() => {});
      }
    } catch {
      // Invalid client cache is ignored.
    }
    let permissionCheckCancelled = false;
    async function restoreRealLocation() {
      const stored = JSON.parse(localStorage.getItem("smartcharging:last-location") || "null");
      if (stored?.latitude != null && stored?.longitude != null) setLocation(stored);
      try {
        let allowed = localStorage.getItem("smartcharging:location-denied") !== "1";
        if (navigator.permissions?.query) {
          const permission = await navigator.permissions.query({ name: "geolocation" });
          allowed = permission.state !== "denied";
        }
        if (permissionCheckCancelled || !allowed) {
          if (!permissionCheckCancelled) setLocation(null);
          return;
        }
      } catch {
        // Permissions API failure must not discard the last valid position.
      }
    }
    restoreRealLocation();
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
    const locationDeniedHandler = () => {
      setLocation(null);
      setNearby([]);
    };
    const stationHandler = (event) => {
      setProposal(null);
      setAgentStationIds(event.detail?.stationIds || []);
      setVerifiedOffers(event.detail?.verifiedOffers || []);
      setOfferConversationId(event.detail?.conversationId || null);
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
    window.addEventListener("smartcharging:location-denied", locationDeniedHandler);
    window.addEventListener("smartcharging:stations-highlighted", stationHandler);
    return () => {
      permissionCheckCancelled = true;
      clearInterval(timer);
      window.removeEventListener("smartcharging:schedule-selected", proposalHandler);
      window.removeEventListener("smartcharging:location-updated", locationHandler);
      window.removeEventListener("smartcharging:location-denied", locationDeniedHandler);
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
  const highlightedIds = [...new Set([
    ...recommendations.map((item) => item.station_id),
    ...agentStationIds,
    ...(nearbyOpen ? nearbyStations.map((item) => item.id) : []),
  ])];
  const selectedRecommendation = recommendations.find((item) => item.station_id === selectedId);
  const selectedVerifiedOffer = verifiedOffers.find((item) => item.station_id === selectedId);
  const connectors = selected?.chargers?.flatMap((charger) => charger.connectors || []) || [];
  const available = connectors.filter((connector) => connector.status === "available").length;
  const maxPower = Math.max(0, ...connectors.map((connector) => Number(connector.max_power_kw || 0)));

  function updateLocation(point) {
    const value = { latitude: point.lat, longitude: point.lon, accuracy_m: 0, observed_at: new Date().toISOString() };
    setLocation(value);
    localStorage.setItem("smartcharging:last-location", JSON.stringify(value));
    localStorage.removeItem("smartcharging:location-denied");
    window.dispatchEvent(new CustomEvent("smartcharging:location-updated", { detail: value }));
  }

  async function confirmProposal() {
    if ((!proposal && !selectedVerifiedOffer) || !selectedId) return;
    setBusy(true); setError("");
    try {
      const result = selectedVerifiedOffer
        ? await api.acceptVerifiedOffer(selectedVerifiedOffer.id, offerConversationId)
        : await api.confirmSchedule(proposal.id, selectedId);
      const stationName = mergedStations.find((item) => item.id === selectedId)?.name || "trạm đã chọn";
      setProposal(null);
      setAgentStationIds([]);
      setVerifiedOffers([]);
      setOfferConversationId(null);
      setSelectedId(null);
      localStorage.removeItem("smartcharging:selected-schedule");
      localStorage.removeItem("smartcharging:agent-stations");
      window.dispatchEvent(new CustomEvent("smartcharging:station-confirmed", {
        detail: { stationName, scheduleId: result?.schedule?.id || result?.id },
      }));
      window.dispatchEvent(new Event("smartcharging:notifications-refresh"));
      await load();
      if (selectedVerifiedOffer) router.push("/dashboard/charging");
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
    setVerifiedOffers([]);
    setOfferConversationId(null);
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
          <div className="map-legend"><span><i className="legend-dot available" />Trạm sẵn sàng</span><span><i className="legend-dot full" />Trạm đang bận</span></div>
          {selected && <StationDetail station={selected} available={available} total={connectors.length} maxPower={maxPower} preferred={selected.id === user?.preferred_station_id} route={selectedVerifiedOffer || selectedRecommendation || selected} offer={selectedVerifiedOffer} canConfirm={Boolean(selectedVerifiedOffer || (proposal && selectedRecommendation))} busy={busy} onConfirm={confirmProposal} onClose={() => setSelectedId(null)} />}
          <div className={`map-overlay-stack${sheetExpanded ? " sheet-expanded" : ""}`}>
            {proposal && <section className="proposal-panel map-corner-popup recommendation-sheet"><button type="button" className="sheet-drag-handle" aria-label={sheetExpanded ? "Thu gọn danh sách" : "Mở rộng danh sách"} onTouchStart={startSheetDrag} onTouchEnd={finishSheetDrag} onClick={() => setSheetExpanded((value) => !value)} /><div className="recommendation-sticky-header"><div className="proposal-heading"><span>Đề xuất của trợ lý</span><button type="button" aria-label="Đóng đề xuất" onClick={closeRecommendationMode}>×</button></div><p>Hiệu lực 3 phút · Chọn trạm để xem và xác nhận.</p></div><div className="recommendation-scroll-body">{recommendations.map((item, index) => <button type="button" className={`proposal-station${item.station_id === selectedId ? " active" : ""}`} key={item.station_id} onClick={() => setSelectedId(item.station_id)}><span><strong>{index + 1}. {item.station_name}</strong><small>{publicEquipmentName(item.charger_name || item.charger_code)} · {formatNumber(item.connector_max_power_kw || item.max_planned_power_kw, " kW")}</small><small>{item.route_distance_km == null ? "Chưa có tuyến đường" : `${formatNumber(item.route_distance_km, " km")} · ${formatNumber(item.route_duration_minutes, " phút")}`}</small></span><strong>{formatNumber(item.user_energy_fee, " đ")}</strong></button>)}<button className="button button-danger button-full cancel-proposal" type="button" disabled={busy} onClick={cancelProposal}>{busy ? "Đang hủy…" : "Hủy đề xuất"}</button></div></section>}

            {!proposal && agentStations.length > 0 && <section className="station-list map-corner-popup recommendation-sheet"><button type="button" className="sheet-drag-handle" aria-label={sheetExpanded ? "Thu gọn danh sách" : "Mở rộng danh sách"} onTouchStart={startSheetDrag} onTouchEnd={finishSheetDrag} onClick={() => setSheetExpanded((value) => !value)} /><div className="recommendation-sticky-header"><div className="station-list-heading"><h2>Trạm trợ lý đề xuất</h2><span><small>{agentStations.length} trạm</small><button type="button" className="map-popup-close" aria-label="Đóng danh sách đề xuất" onClick={closeRecommendationMode}>×</button></span></div></div><div className="recommendation-scroll-body">{agentStations.map((station, index) => { const ports = (station.chargers || []).flatMap((charger) => charger.connectors || []); const free = ports.filter((connector) => connector.status === "available").length; const stationMaxPower = Math.max(0, ...ports.map((connector) => Number(connector.max_power_kw || 0))); return <button type="button" key={station.id} className={`station-list-item${station.id === selectedId ? " active" : ""}`} onClick={() => setSelectedId(station.id)}><span className={`station-availability${free ? "" : " full"}`}>{index + 1}</span><span><strong>{station.name}</strong><small>{formatNumber(stationMaxPower, " kW")} · {station.route_distance_km == null ? "Chưa có tuyến đường" : `${formatNumber(station.route_distance_km, " km")} · ${formatNumber(station.route_duration_minutes, " phút")}`}</small></span><span>{free}/{ports.length} cổng trống</span></button>; })}</div></section>}

            {nearbyOpen ? <section className="station-list map-corner-popup"><div className="station-list-heading"><h2>Trạm gần bạn</h2><span><small>{nearbyStations.length} trạm</small><button type="button" className="map-popup-close" aria-label="Đóng danh sách trạm gần bạn" onClick={() => setNearbyOpen(false)}>×</button></span></div>{!location && <div className="station-list-empty">Đang chờ quyền truy cập vị trí…</div>}{location && nearbyStations.length === 0 && <div className="station-list-empty">Không có trạm trong bán kính {radius} km.</div>}{nearbyStations.map((station) => { const ports = (station.chargers || []).flatMap((charger) => charger.connectors || []); const free = ports.filter((connector) => connector.status === "available").length; return <button type="button" key={station.id} className={`station-list-item${station.id === selectedId ? " active" : ""}`} onClick={() => { setSelectedId(station.id); setNearbyOpen(false); }}><span className={`station-availability${free ? "" : " full"}`}>{free}</span><span><strong>{station.name}</strong><small>{`${formatNumber(station.route_distance_km, " km")} · ${formatNumber(station.route_duration_minutes, " phút")}`}</small></span><span>{free}/{ports.length} cổng trống</span></button>; })}</section> : <button type="button" className="map-nearby-toggle" onClick={() => setNearbyOpen(true)}>Trạm gần bạn · {nearbyStations.length}</button>}
          </div>
        </section>
      </div>
    </div>
  );
}

function StationDetail({ station, available, total, maxPower, preferred, route, offer, canConfirm, busy, onConfirm, onClose }) {
  const statusLabel = station.status === "active" ? "Đang hoạt động" : station.status;
  const travelMinutes = route?.route_duration_minutes ?? route?.travel_minutes;
  return <section className="station-detail-card station-detail-popup"><button type="button" className="station-popup-close" aria-label="Đóng chi tiết trạm" onClick={onClose}>×</button><div className="station-detail-top"><div><span className="page-kicker">{offer ? "Trạm trợ lý đề xuất" : preferred ? "Trạm ưu tiên" : "Chi tiết trạm"}</span><h2>{station.name}</h2><p>{station.address || "Chưa cập nhật địa chỉ"}</p></div><StatusBadge status={station.status} /></div><div className="station-live-grid"><div><small>Cổng trống</small><strong className={available ? "good" : "bad"}>{available}/{total}</strong></div><div><small>Công suất tối đa</small><strong>{formatNumber(maxPower, " kW")}</strong></div><div><small>Khoảng cách</small><strong>{route?.route_distance_km == null ? "—" : formatNumber(route.route_distance_km, " km")}</strong></div><div><small>Thời gian đi</small><strong>{travelMinutes == null ? "—" : formatNumber(travelMinutes, " phút")}</strong></div>{offer && <div><small>Chi phí dự kiến</small><strong>{offer.user_energy_fee == null ? "—" : formatNumber(offer.user_energy_fee, " đ")}</strong></div>}{offer?.expected_final_soc != null && <div><small>Mức pin dự kiến</small><strong>{formatNumber(offer.expected_final_soc, "%")}</strong></div>}</div>{offer && <div className="station-status-line">Dự kiến sạc từ {formatDateTime(offer.charging_start_at)} đến {formatDateTime(offer.completion_at)} bằng {publicEquipmentName(offer.charger_code)}, cổng số {offer.connector_number}.</div>}{offer?.is_partial_fulfillment && <div className="alert partial-charge-note">Không đủ thời gian để đạt {formatNumber(offer.requested_target_soc, "%")}. Đây là phương án sạc một phần đã được kiểm tra, dự kiến đạt khoảng {formatNumber(offer.expected_final_soc, "%")} trước giờ lấy xe.</div>}{offer && <DecisionEvidence offer={offer} /> }<div className="station-status-line"><span className={`live-dot${available ? "" : " busy"}`} />{statusLabel} · cập nhật lúc {formatDateTime(station.updated_at)}</div>{canConfirm && <button className="button button-primary button-full confirm-station" type="button" disabled={busy} onClick={onConfirm}>{busy ? "Đang kiểm tra lại dữ liệu…" : "Chọn phương án này"}</button>}</section>;
}

function DecisionEvidence({ offer }) {
  const evidenceCount = offer.evidence_refs?.length || 0;
  return <details className="decision-evidence"><summary>Vì sao trợ lý đề xuất trạm này?</summary><ul><li>Hệ thống đã tìm được lịch sạc đáp ứng các giới hạn về thời gian, công suất và tình trạng trạm.</li><li>Thời gian di chuyển theo {routingSourceLabel(offer.routing_source)} khoảng {offer.travel_minutes} phút.</li>{offer.economic_rank === 1 && <li>Phương án này được ưu tiên sau khi cân nhắc khả năng hoàn thành và tổng chi phí dự kiến.</li>}{offer.canonical_rank === 1 && <li>Đây là phương án cân bằng tốt nhất giữa thời gian di chuyển và thời điểm hoàn thành.</li>}</ul><dl><div><dt>Kết quả</dt><dd>{offer.is_partial_fulfillment ? "Sạc một phần khả thi" : "Đáp ứng yêu cầu"}</dd></div><div><dt>Kiểm tra an toàn</dt><dd>{verificationLabel(offer.verification_status)}</dd></div><div><dt>Nguồn kiểm chứng</dt><dd>{evidenceCount ? `${evidenceCount} nguồn` : "Đã ghi nhận"}</dd></div></dl><p>Đây là phương án đề xuất, chưa phải lịch đã xác nhận. Khi bạn chọn, hệ thống sẽ kiểm tra lại tình trạng mới nhất trước khi tạo lịch.</p></details>;
}

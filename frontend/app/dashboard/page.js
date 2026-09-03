"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { MapPicker } from "@/components/MapPicker";
import { ChargingRequestForm } from "@/components/ChargingRequestForm";
import { NavIcon } from "@/components/Icons";
import { useAuth } from "@/components/providers/AuthProvider";
import { useStationDiscovery } from "@/features/stations/useStationDiscovery";
import { api } from "@/lib/api/domain";
import { chargingRequestFormEnabled } from "@/lib/feature-flags";
import { formatDateTime, formatNumber, STATUS_LABELS } from "@/lib/format";
import { publicEquipmentName, routingSourceLabel, verificationLabel } from "@/lib/vehicle-image";
import { preferLocation } from "@/lib/location";
import { stationSummaryData } from "@/lib/station-discovery";

export default function ResidentMapPage() {
  const router = useRouter();
  const { user } = useAuth();
  const {
    stations,
    error: discoveryError,
    requestViewport,
    loadDetail,
    loadRoute,
    loadOperationalStations,
    mergeStations,
  } = useStationDiscovery();
  const [nearby, setNearby] = useState([]);
  const [location, setLocation] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [nearbyOpen, setNearbyOpen] = useState(false);
  const [agentStationIds, setAgentStationIds] = useState([]);
  const [verifiedOffers, setVerifiedOffers] = useState([]);
  const [offerConversationId, setOfferConversationId] = useState(null);
  const [mapPresentation, setMapPresentation] = useState(null);
  const [sheetState, setSheetState] = useState("default");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [requestFormOpen, setRequestFormOpen] = useState(false);
  const requestFormTriggerRef = useRef(null);
  const sheetTouchStart = useRef(null);
  const sheetDragHandled = useRef(false);
  const radius = Math.min(10, Number(user?.max_search_radius_km || 10));

  useEffect(() => {
    try {
      const storedStations = JSON.parse(localStorage.getItem("smartcharging:agent-stations") || "null");
      if (storedStations?.stationIds && storedStations.presentation === "recommendations") {
        setAgentStationIds(storedStations.stationIds);
        setVerifiedOffers(storedStations.verifiedOffers || []);
        setOfferConversationId(storedStations.conversationId || null);
        setMapPresentation(storedStations.presentation || null);
        if (storedStations.focusId) setSelectedId(storedStations.focusId);
      } else if (storedStations) {
        localStorage.removeItem("smartcharging:agent-stations");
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
    const locationHandler = (event) => setLocation(event.detail);
    const locationDeniedHandler = () => {
      setLocation(null);
      setNearby([]);
    };
    const stationHandler = (event) => {
      setAgentStationIds(event.detail?.stationIds || []);
      setVerifiedOffers(event.detail?.verifiedOffers || []);
      setOfferConversationId(event.detail?.conversationId || null);
      setMapPresentation(event.detail?.presentation || null);
      setSheetState("default");
      setNearbyOpen(false);
      if (event.detail?.focusId) {
        setSelectedId(event.detail.focusId);
        setNearbyOpen(false);
      } else {
        setSelectedId(null);
      }
    };
    window.addEventListener("smartcharging:location-updated", locationHandler);
    window.addEventListener("smartcharging:location-denied", locationDeniedHandler);
    window.addEventListener("smartcharging:stations-highlighted", stationHandler);
    return () => {
      permissionCheckCancelled = true;
      window.removeEventListener("smartcharging:location-updated", locationHandler);
      window.removeEventListener("smartcharging:location-denied", locationDeniedHandler);
      window.removeEventListener("smartcharging:stations-highlighted", stationHandler);
    };
  }, []);

  useEffect(() => {
    if (!chargingRequestFormEnabled) return;
    if (localStorage.getItem("smartcharging:resume-charging-request-form") !== "1") return;
    localStorage.removeItem("smartcharging:resume-charging-request-form");
    setRequestFormOpen(true);
  }, []);

  useEffect(() => {
    if (!location) { setNearby([]); return; }
    api.nearbyStations(location.latitude, location.longitude, radius)
      .then((items) => { setNearby(items); mergeStations(items); })
      .catch(() => setNearby([]));
  }, [location, mergeStations, radius]);

  useEffect(() => {
    if (!agentStationIds.length) return;
    loadOperationalStations(agentStationIds).catch((loadError) => setError(loadError.message));
  }, [agentStationIds, loadOperationalStations]);

  const mergedStations = useMemo(() => (stations || []).map((station) => ({
    ...station,
    ...(nearby.find((item) => item.id === station.id) || {}),
  })), [nearby, stations]);
  const selected = mergedStations.find((station) => station.id === selectedId) || null;
  const nearbyStations = useMemo(
    () => [...nearby].sort((left, right) => Number(left.route_distance_km ?? Number.MAX_SAFE_INTEGER) - Number(right.route_distance_km ?? Number.MAX_SAFE_INTEGER)),
    [nearby],
  );
  const agentStations = useMemo(
    () => mapPresentation === "recommendations" ? agentStationIds
      .map((id) => mergedStations.find((station) => station.id === id))
      .filter(Boolean) : [],
    [agentStationIds, mapPresentation, mergedStations],
  );
  const highlightedIds = [...new Set([
    ...agentStationIds,
    ...(nearbyOpen ? nearbyStations.map((item) => item.id) : []),
  ])];
  const selectedVerifiedOffer = verifiedOffers.find((item) => item.station_id === selectedId);
  const connectors = selected?.chargers?.flatMap((charger) => charger.connectors || []) || [];
  const available = connectors.filter((connector) => connector.status === "available").length;
  const availabilityKnown = selected?.availability_status !== "unknown" || connectors.length > 0;
  const maxPower = Math.max(0, ...connectors.map((connector) => Number(connector.max_power_kw || 0)));

  function updateLocation(point) {
    const candidate = { latitude: point.lat, longitude: point.lon, accuracy_m: point.accuracy_m ?? 0, observed_at: new Date().toISOString() };
    const value = preferLocation(location, candidate);
    if (!value || value === location) return;
    setLocation(value);
    localStorage.setItem("smartcharging:last-location", JSON.stringify(value));
    localStorage.removeItem("smartcharging:location-denied");
    window.dispatchEvent(new CustomEvent("smartcharging:location-updated", { detail: value }));
  }

  function showFormRecommendation({ request, recommendation }) {
    const offers = recommendation.offers || [];
    const selection = {
      stationIds: offers.map((item) => item.station_id),
      focusId: offers[0]?.station_id || null,
      presentation: "recommendations",
      verifiedOffers: offers,
      conversationId: null,
      requestId: request.id,
    };
    localStorage.setItem("smartcharging:agent-stations", JSON.stringify(selection));
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", { detail: selection }));
  }

  async function confirmProposal() {
    if (!selectedVerifiedOffer || !selectedId) return;
    setBusy(true); setError("");
    try {
      const result = await api.acceptVerifiedOffer(selectedVerifiedOffer.id, offerConversationId);
      const stationName = mergedStations.find((item) => item.id === selectedId)?.name || "trạm đã chọn";
      setAgentStationIds([]);
      setVerifiedOffers([]);
      setOfferConversationId(null);
      setMapPresentation(null);
      setSelectedId(null);
      localStorage.removeItem("smartcharging:agent-stations");
      window.dispatchEvent(new CustomEvent("smartcharging:station-confirmed", {
        detail: { stationName, scheduleId: result?.schedule?.id || result?.id },
      }));
      window.dispatchEvent(new Event("smartcharging:notifications-refresh"));
      router.push("/dashboard/charging");
    } catch (actionError) {
      setError(actionError.message);
    } finally {
      setBusy(false);
    }
  }

  function closeRecommendationMode() {
    setAgentStationIds([]);
    setVerifiedOffers([]);
    setOfferConversationId(null);
    setMapPresentation(null);
    setSelectedId(null);
    setSheetState("default");
    localStorage.removeItem("smartcharging:agent-stations");
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", {
      detail: { stationIds: [], focusId: null },
    }));
    window.history.replaceState({}, "", "/dashboard");
  }

  function closeStationDetail() {
    setSelectedId(null);
    if (mapPresentation !== "station" && mapPresentation !== "directions") return;
    setAgentStationIds([]);
    setVerifiedOffers([]);
    setOfferConversationId(null);
    setMapPresentation(null);
    localStorage.removeItem("smartcharging:agent-stations");
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", {
      detail: { stationIds: [], focusId: null, presentation: null },
    }));
  }

  function startSheetDrag(event) {
    sheetTouchStart.current = event.touches?.[0]?.clientY ?? null;
    sheetDragHandled.current = false;
  }

  function finishSheetDrag(event) {
    const start = sheetTouchStart.current;
    const end = event.changedTouches?.[0]?.clientY;
    sheetTouchStart.current = null;
    if (start == null || end == null) return;
    const delta = start - end;
    if (delta > 35) {
      sheetDragHandled.current = true;
      setSheetState((state) => state === "collapsed" ? "default" : "expanded");
      return;
    }
    if (delta < -80) {
      sheetDragHandled.current = true;
      setSheetState("collapsed");
      return;
    }
    if (delta < -35) {
      sheetDragHandled.current = true;
      setSheetState((state) => state === "expanded" ? "default" : "collapsed");
    }
  }

  function toggleSheetState() {
    if (sheetDragHandled.current) {
      sheetDragHandled.current = false;
      return;
    }
    setSheetState((state) => state === "collapsed" ? "default" : state === "default" ? "expanded" : "collapsed");
  }

  return (
    <div className="resident-map-page">
      {chargingRequestFormEnabled && <ChargingRequestForm open={requestFormOpen} onClose={() => setRequestFormOpen(false)} onRecommended={showFormRecommendation} triggerRef={requestFormTriggerRef} />}
      {(error || discoveryError) && <div className="alert alert-error resident-map-error">{error || discoveryError.message}</div>}
      <div className="resident-map-layout">
        <section className="resident-map-canvas">
          {chargingRequestFormEnabled && <button ref={requestFormTriggerRef} type="button" className="request-form-toggle" onClick={() => setRequestFormOpen(true)}>+ Lập kế hoạch sạc</button>}
          <MapPicker
            latitude={location?.latitude}
            longitude={location?.longitude}
            onChange={updateLocation}
            onStationSelect={(station) => {
              setSelectedId(station.id);
              setNearbyOpen(false);
              loadDetail(station).catch((loadError) => setError(loadError.message));
              if (station.route_distance_km == null) {
                loadRoute(station, location).catch((loadError) => setError(loadError.message));
              }
            }}
            stations={mergedStations}
            onViewportChange={requestViewport}
            cameraStorageKey="smartcharging:resident-map-camera"
            editable={false}
            showLocate
            selectedStationId={selectedId}
            highlightedStationIds={highlightedIds}
            routeOrigin={location}
            routeDestination={selected ? { latitude: selected.latitude, longitude: selected.longitude } : null}
          />
          <div className="map-legend"><span><i className="legend-dot available" />Trạm sẵn sàng</span><span><i className="legend-dot full" />Trạm đang bận</span></div>
          {selected && <StationDetail station={selected} available={available} availabilityKnown={availabilityKnown} total={connectors.length} maxPower={maxPower} preferred={selected.id === user?.preferred_station_id} route={selectedVerifiedOffer || selected} offer={selectedVerifiedOffer} canConfirm={Boolean(selectedVerifiedOffer)} busy={busy} onConfirm={confirmProposal} onClose={closeStationDetail} />}
          <div className={`map-overlay-stack${agentStations.length > 0 || nearbyOpen ? " has-sheet" : ""}${sheetState === "collapsed" ? " sheet-collapsed" : sheetState === "expanded" ? " sheet-expanded" : ""}`}>
            {agentStations.length > 0 && <section className="station-list map-corner-popup recommendation-sheet"><button type="button" className="sheet-drag-handle" aria-label={sheetState === "collapsed" ? "Hiện danh sách" : sheetState === "expanded" ? "Thu gọn danh sách" : "Mở rộng danh sách"} onTouchStart={startSheetDrag} onTouchEnd={finishSheetDrag} onClick={toggleSheetState} /><div className="recommendation-sticky-header"><div className="station-list-heading"><h2>Trạm trợ lý đề xuất</h2><span><small>{agentStations.length} trạm</small><button type="button" className="map-popup-close" aria-label="Đóng danh sách đề xuất" onClick={closeRecommendationMode}>×</button></span></div></div><div className="recommendation-scroll-body">{agentStations.map((station, index) => { const ports = (station.chargers || []).flatMap((charger) => charger.connectors || []); const free = ports.filter((connector) => connector.status === "available").length; const stationMaxPower = Math.max(0, ...ports.map((connector) => Number(connector.max_power_kw || 0))); return <button type="button" key={station.id} className={`station-list-item${station.id === selectedId ? " active" : ""}`} onClick={() => { setSelectedId(station.id); loadDetail(station).catch((loadError) => setError(loadError.message)); }}><span className={`station-availability${free ? "" : " full"}`}>{index + 1}</span><span><strong>{station.name}</strong><small>{formatNumber(stationMaxPower, " kW")} · {station.route_distance_km == null ? "Chưa có tuyến đường" : `${formatNumber(station.route_distance_km, " km")} · ${formatNumber(station.route_duration_minutes, " phút")}`}</small></span><span>{free}/{ports.length} cổng trống</span></button>; })}</div></section>}

            {nearbyOpen ? <section className="station-list map-corner-popup recommendation-sheet"><button type="button" className="sheet-drag-handle" aria-label={sheetState === "collapsed" ? "Hiện danh sách" : sheetState === "expanded" ? "Thu gọn danh sách" : "Mở rộng danh sách"} onTouchStart={startSheetDrag} onTouchEnd={finishSheetDrag} onClick={toggleSheetState} /><div className="recommendation-sticky-header"><div className="station-list-heading"><h2>Trạm gần bạn</h2><span><small>{nearbyStations.length} trạm</small><button type="button" className="map-popup-close" aria-label="Đóng danh sách trạm gần bạn" onClick={() => setNearbyOpen(false)}>×</button></span></div></div><div className="recommendation-scroll-body">{!location && <div className="station-list-empty">Đang chờ quyền truy cập vị trí…</div>}{location && nearbyStations.length === 0 && <div className="station-list-empty">Không có trạm trong bán kính {radius} km.</div>}{nearbyStations.map((station) => { const ports = (station.chargers || []).flatMap((charger) => charger.connectors || []); const free = ports.filter((connector) => connector.status === "available").length; return <button type="button" key={station.id} className={`station-list-item${station.id === selectedId ? " active" : ""}`} onClick={() => { setSelectedId(station.id); setNearbyOpen(false); loadDetail(station).catch((loadError) => setError(loadError.message)); }}><span className={`station-availability${free ? "" : " full"}`}>{free}</span><span><strong>{station.name}</strong><small>{station.route_distance_km == null ? "Chưa có tuyến đường" : `${formatNumber(station.route_distance_km, " km")} · ${formatNumber(station.route_duration_minutes, " phút")}`}</small></span><span>{free}/{ports.length} cổng trống</span></button>; })}</div></section> : <button type="button" className="map-nearby-toggle" onClick={() => { setSheetState("default"); setNearbyOpen(true); }}>Trạm gần bạn · {nearbyStations.length}</button>}
          </div>
        </section>
      </div>
    </div>
  );
}

function StationDetail({ station, available, availabilityKnown, total, maxPower, preferred, route, offer, canConfirm, busy, onConfirm, onClose }) {
  const [sheetState, setSheetState] = useState("default");
  const touchStart = useRef(null);
  const dragHandled = useRef(false);
  const statusLabel = station.status === "active"
    ? "Đang hoạt động"
    : STATUS_LABELS[station.status] || station.status || "Chưa rõ trạng thái";
  const summary = stationSummaryData({ available, availabilityKnown, total, route });
  const connectors = (station.chargers || []).flatMap((charger) => charger.connectors || []);
  const connectorGroups = [...connectors.reduce((groups, connector) => {
    const power = Number(connector.max_power_kw);
    if (!Number.isFinite(power) || power <= 0) return groups;
    groups.set(power, (groups.get(power) || 0) + 1);
    return groups;
  }, new Map()).entries()]
    .map(([power, count]) => ({ power, count }))
    .sort((left, right) => right.power - left.power);
  if (!connectorGroups.length && total > 0 && Number(maxPower) > 0) {
    connectorGroups.push({ power: Number(maxPower), count: total });
  }

  useEffect(() => {
    setSheetState("default");
  }, [station.id]);

  function startDrag(event) {
    touchStart.current = event.touches?.[0]?.clientY ?? null;
    dragHandled.current = false;
  }

  function finishDrag(event) {
    const start = touchStart.current;
    const end = event.changedTouches?.[0]?.clientY;
    touchStart.current = null;
    if (start == null || end == null) return;
    const delta = start - end;
    if (delta > 35) {
      dragHandled.current = true;
      setSheetState("default");
      return;
    }
    if (delta < -35) {
      dragHandled.current = true;
      setSheetState("collapsed");
    }
  }

  function toggleExpanded() {
    if (dragHandled.current) {
      dragHandled.current = false;
      return;
    }
    setSheetState((state) => state === "collapsed" ? "default" : "collapsed");
  }

  return (
    <section
      className={`station-detail-card station-detail-popup${offer ? " has-offer" : ""}${sheetState === "collapsed" ? " detail-collapsed" : ""}`}
      data-route-distance={route?.route_distance_km ?? ""}
      data-availability-known={availabilityKnown}
      data-available-connectors={available}
    >
      <button
        type="button"
        className="station-detail-drag-handle"
        aria-label={sheetState === "collapsed" ? "Hiện chi tiết trạm" : "Thu gọn chi tiết trạm"}
        aria-expanded={sheetState !== "collapsed"}
        onTouchStart={startDrag}
        onTouchEnd={finishDrag}
        onClick={toggleExpanded}
      />
      <button type="button" className="station-popup-close" aria-label="Đóng chi tiết trạm" onClick={onClose}>×</button>
      <div className="station-detail-top">
        <span className="station-detail-type-icon"><NavIcon name="bolt" /></span>
        <span className="station-detail-type-label">
          {offer ? "Trạm sạc ô tô điện · Trợ lý đề xuất" : preferred ? "Trạm sạc ô tô điện · Trạm ưu tiên" : "Trạm sạc ô tô điện"}
        </span>
      </div>
      <h2>{station.name}</h2>
      <p className={`station-operation-status station-operation-${station.status || "unknown"}`}>{statusLabel}</p>
      <div className="station-summary-row" aria-label="Thông tin tóm tắt trạm">
        <span className={`station-summary-availability${summary.hasAvailableConnector ? " has-availability" : ""}`}>
          {summary.hasKnownAvailability ? (
            <><strong>{available}/{total}</strong> cổng trống</>
          ) : summary.availabilityText}
        </span>
        <span className="station-summary-item"><span aria-hidden="true">·</span>{summary.distanceText}</span>
        <span className="station-summary-item"><span aria-hidden="true">·</span>{summary.durationText}</span>
      </div>
      <section className="station-detail-section station-address-block">
        <h3>Địa chỉ</h3>
        <p>{station.address || "Chưa cập nhật địa chỉ"}</p>
      </section>
      <section className="station-detail-section station-connector-block">
        <h3>Loại cổng sạc</h3>
        {connectorGroups.length ? (
          <ul>{connectorGroups.map((group) => <li key={group.power}>{group.count} cổng {formatNumber(group.power, " kW")}</li>)}</ul>
        ) : (
          <p className="station-connector-empty">Chưa có dữ liệu loại cổng</p>
        )}
      </section>
      {offer && <div className="station-status-line">Dự kiến sạc từ {formatDateTime(offer.charging_start_at)} đến {formatDateTime(offer.completion_at)} bằng {publicEquipmentName(offer.charger_code)}, cổng số {offer.connector_number}.</div>}
      {offer?.is_partial_fulfillment && <div className="alert partial-charge-note">Không đủ thời gian để đạt {formatNumber(offer.requested_target_soc, "%")}. Đây là phương án sạc một phần đã được kiểm tra, dự kiến đạt khoảng {formatNumber(offer.expected_final_soc, "%")} trước giờ lấy xe.</div>}
      {offer && <DecisionEvidence offer={offer} />}
      <div className="station-status-line">Cập nhật lúc {formatDateTime(station.updated_at)}</div>
      {canConfirm && <button className="button button-primary button-full confirm-station" type="button" disabled={busy} onClick={onConfirm}>{busy ? "Đang kiểm tra lại dữ liệu…" : "Chọn phương án này"}</button>}
    </section>
  );
}

function DecisionEvidence({ offer }) {
  const evidenceCount = offer.evidence_refs?.length || 0;
  return <details className="decision-evidence"><summary>Vì sao trợ lý đề xuất trạm này?</summary><ul><li>Hệ thống đã tìm được lịch sạc đáp ứng các giới hạn về thời gian, công suất và tình trạng trạm.</li><li>Thời gian di chuyển theo {routingSourceLabel(offer.routing_source)} khoảng {offer.travel_minutes} phút.</li>{offer.economic_rank === 1 && <li>Phương án này được ưu tiên sau khi cân nhắc khả năng hoàn thành và tổng chi phí dự kiến.</li>}{offer.canonical_rank === 1 && <li>Đây là phương án cân bằng tốt nhất giữa thời gian di chuyển và thời điểm hoàn thành.</li>}</ul><dl><div><dt>Kết quả</dt><dd>{offer.is_partial_fulfillment ? "Sạc một phần khả thi" : "Đáp ứng yêu cầu"}</dd></div><div><dt>Kiểm tra an toàn</dt><dd>{verificationLabel(offer.verification_status)}</dd></div><div><dt>Nguồn kiểm chứng</dt><dd>{evidenceCount ? `${evidenceCount} nguồn` : "Đã ghi nhận"}</dd></div></dl><p>Đây là phương án đề xuất, chưa phải lịch đã xác nhận. Khi bạn chọn, hệ thống sẽ kiểm tra lại tình trạng mới nhất trước khi tạo lịch.</p></details>;
}

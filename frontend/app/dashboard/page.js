"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { MapPicker } from "@/components/MapPicker";
import { ChargingRequestForm } from "@/components/ChargingRequestForm";
import { MobileStationMapControls } from "@/components/MobileStationMapControls";
import { MobileStationSheet } from "@/components/MobileStationSheet";
import { StatusBadge } from "@/components/StatusBadge";
import { useAuth } from "@/components/providers/AuthProvider";
import { useStationDiscovery } from "@/features/stations/useStationDiscovery";
import { api } from "@/lib/api/domain";
import { chargingRequestFormEnabled } from "@/lib/feature-flags";
import { formatDateTime, formatNumber } from "@/lib/format";
import { geocodeAddress } from "@/lib/geocoding";
import { publicEquipmentName, routingSourceLabel, verificationLabel } from "@/lib/vehicle-image";
import { preferLocation } from "@/lib/location";
import { filterMobileStations, includeRequiredStations, summarizeMobileStations, toMobileStation } from "@/lib/mobile-station-map";
import { mockMobileStationPresentation } from "@/lib/mobile-station-mock";

export default function ResidentMapPage() {
  const router = useRouter();
  const { user } = useAuth();
  const {
    stations,
    hasMore,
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
  const [routeTarget, setRouteTarget] = useState(null);
  const [nearbyOpen, setNearbyOpen] = useState(false);
  const [agentStationIds, setAgentStationIds] = useState([]);
  const [verifiedOffers, setVerifiedOffers] = useState([]);
  const [offerConversationId, setOfferConversationId] = useState(null);
  const [mapPresentation, setMapPresentation] = useState(null);
  const [sheetExpanded, setSheetExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [requestFormOpen, setRequestFormOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [locationSearchActive, setLocationSearchActive] = useState(false);
  const [activeFilter, setActiveFilter] = useState("all");
  const [searching, setSearching] = useState(false);
  const [routingStationId, setRoutingStationId] = useState(null);
  const [cameraTarget, setCameraTarget] = useState(null);
  const requestFormTriggerRef = useRef(null);
  const sheetTouchStart = useRef(null);
  const radius = Math.min(10, Number(user?.max_search_radius_km || 10));

  useEffect(() => {
    try {
      const storedStations = JSON.parse(localStorage.getItem("smartcharging:agent-stations") || "null");
      if (storedStations?.stationIds && storedStations.presentation === "recommendations") {
        setAgentStationIds(storedStations.stationIds);
        setVerifiedOffers(storedStations.verifiedOffers || []);
        setOfferConversationId(storedStations.conversationId || null);
        setMapPresentation(storedStations.presentation || null);
        setSheetExpanded(true);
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
      setSheetExpanded(false);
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
  const selected = mergedStations.find((station) => String(station.id) === String(selectedId)) || null;
  const nearbyStations = useMemo(
    () => [...nearby].sort((left, right) => Number(left.route_distance_km ?? Number.MAX_SAFE_INTEGER) - Number(right.route_distance_km ?? Number.MAX_SAFE_INTEGER)),
    [nearby],
  );
  const agentStations = useMemo(
    () => mapPresentation === "recommendations" ? agentStationIds
      .map((id) => mergedStations.find((station) => String(station.id) === String(id)))
      .filter(Boolean) : [],
    [agentStationIds, mapPresentation, mergedStations],
  );
  const mobileStations = useMemo(() => {
    const recommended = new Set(agentStationIds.map(String));
    const source = includeRequiredStations(
      nearbyStations.length > 0 ? nearbyStations : mergedStations,
      agentStations,
    );
    const normalized = source.map((station) => ({
      ...toMobileStation(station),
      ...mockMobileStationPresentation(station),
    }));
    return filterMobileStations(normalized, {
      query: locationSearchActive ? "" : searchQuery,
      filter: activeFilter,
      requiredIds: agentStationIds,
    }).sort((left, right) => {
      const recommendationOrder = Number(recommended.has(String(right.id))) - Number(recommended.has(String(left.id)));
      if (recommendationOrder) return recommendationOrder;
      return Number(left.distanceKm ?? Number.MAX_SAFE_INTEGER) - Number(right.distanceKm ?? Number.MAX_SAFE_INTEGER);
    });
  }, [activeFilter, agentStationIds, agentStations, locationSearchActive, mergedStations, nearbyStations, searchQuery]);
  const mobileSummary = useMemo(() => summarizeMobileStations(mobileStations), [mobileStations]);
  const recommendationMode = mapPresentation === "recommendations" && agentStationIds.length > 0;
  const mobileSheetSummary = useMemo(() => {
    if (!recommendationMode) return mobileSummary;
    const recommended = new Set(agentStationIds.map(String));
    return summarizeMobileStations(mobileStations.filter((station) => recommended.has(String(station.id))));
  }, [agentStationIds, mobileStations, mobileSummary, recommendationMode]);
  const selectedMapStation = mobileStations.find((station) => String(station.id) === String(selectedId)) || null;
  const highlightedIds = [...new Set([
    ...agentStationIds,
    ...(nearbyOpen ? nearbyStations.map((item) => item.id) : []),
  ])];
  const selectedVerifiedOffer = verifiedOffers.find((item) => String(item.station_id) === String(selectedId));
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

  function requestCurrentLocation() {
    return new Promise((resolve, reject) => {
      if (!navigator.geolocation) {
        reject(new Error("Trình duyệt không hỗ trợ định vị để chỉ đường."));
        return;
      }
      navigator.geolocation.getCurrentPosition(
        ({ coords }) => {
          const point = { lat: coords.latitude, lon: coords.longitude, accuracy_m: coords.accuracy };
          updateLocation(point);
          resolve({ latitude: coords.latitude, longitude: coords.longitude, accuracy_m: coords.accuracy });
        },
        () => reject(new Error("Cần bật quyền vị trí để hiển thị chỉ đường đến trạm.")),
        { enableHighAccuracy: true, maximumAge: 30_000, timeout: 10_000 },
      );
    });
  }

  async function selectStation(station, { navigate = false } = {}) {
    const canonicalStation = mergedStations.find((item) => String(item.id) === String(station.id));
    const targetLatitude = Number(station.latitude ?? canonicalStation?.latitude);
    const targetLongitude = Number(station.longitude ?? canonicalStation?.longitude);
    const stationRouteTarget = Number.isFinite(targetLatitude) && Number.isFinite(targetLongitude)
      ? { latitude: targetLatitude, longitude: targetLongitude }
      : null;
    setSelectedId(station.id);
    if (stationRouteTarget) setRouteTarget(stationRouteTarget);
    setNearbyOpen(false);
    setSheetExpanded(false);
    setError("");
    let routeLocation = location;
    if (navigate && !routeLocation) {
      setRoutingStationId(station.id);
      try {
        routeLocation = await requestCurrentLocation();
      } catch (locationError) {
        setError(locationError.message);
        return;
      } finally {
        setRoutingStationId(null);
      }
    }
    if (navigate && stationRouteTarget) setRouteTarget(stationRouteTarget);
    try {
      await loadDetail(station);
      if (routeLocation && station.route_distance_km == null) await loadRoute(station, routeLocation);
    } catch (loadError) {
      setError(loadError.message);
    }
  }

  async function searchStationOrLocation(event) {
    event.preventDefault();
    const query = searchQuery.trim();
    if (!query) return;
    const stationMatch = filterMobileStations(
      (nearbyStations.length > 0 ? nearbyStations : mergedStations).map(toMobileStation),
      { query, filter: activeFilter },
    )[0];
    if (stationMatch) {
      setLocationSearchActive(false);
      setCameraTarget({ latitude: stationMatch.latitude, longitude: stationMatch.longitude, key: Date.now() });
      await selectStation(stationMatch, { collapseSheet: true });
      return;
    }
    setSearching(true);
    setError("");
    try {
      const result = await geocodeAddress(query, location);
      if (!result) throw new Error("Không tìm thấy vị trí phù hợp. Hãy nhập địa chỉ cụ thể hơn.");
      setLocationSearchActive(true);
      setCameraTarget({ latitude: result.latitude, longitude: result.longitude, key: Date.now() });
      setSelectedId(null);
      setRouteTarget(null);
      setSheetExpanded(
        event.detail?.presentation === "recommendations"
        && (event.detail?.stationIds || []).length > 0,
      );
    } catch (searchError) {
      setError(searchError.message);
    } finally {
      setSearching(false);
    }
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
      setRouteTarget(null);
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
    setRouteTarget(null);
    setSheetExpanded(false);
    localStorage.removeItem("smartcharging:agent-stations");
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", {
      detail: { stationIds: [], focusId: null },
    }));
    window.history.replaceState({}, "", "/dashboard");
  }

  function closeStationDetail() {
    setSelectedId(null);
    setRouteTarget(null);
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
  }

  function finishSheetDrag(event) {
    const start = sheetTouchStart.current;
    const end = event.changedTouches?.[0]?.clientY;
    sheetTouchStart.current = null;
    if (start == null || end == null) return;
    if (start - end > 35) setSheetExpanded(true);
    if (end - start > 35) setSheetExpanded(false);
  }

  return (
    <div className="resident-map-page">
      {chargingRequestFormEnabled && <ChargingRequestForm open={requestFormOpen} onClose={() => setRequestFormOpen(false)} onRecommended={showFormRecommendation} triggerRef={requestFormTriggerRef} />}
      {(error || discoveryError) && <div className="alert alert-error resident-map-error">{error || discoveryError.message}</div>}
      <div className="resident-map-layout">
        <section className="resident-map-canvas">
          <MobileStationMapControls
            query={searchQuery}
            activeFilter={activeFilter}
            searching={searching}
            onQueryChange={(value) => { setSearchQuery(value); setLocationSearchActive(false); }}
            onSearch={searchStationOrLocation}
            onFilterChange={setActiveFilter}
          />
          {chargingRequestFormEnabled && <button ref={requestFormTriggerRef} type="button" className="request-form-toggle" onClick={() => setRequestFormOpen(true)}>+ Lập kế hoạch sạc</button>}
          <MapPicker
            latitude={location?.latitude}
            longitude={location?.longitude}
            onChange={updateLocation}
            onStationSelect={(station) => selectStation(station)}
            stations={mobileStations}
            onViewportChange={requestViewport}
            cameraStorageKey="smartcharging:resident-map-camera"
            editable={false}
            showLocate
            selectedStationId={selectedId}
            highlightedStationIds={highlightedIds}
            recommendedStationIds={mapPresentation === "recommendations" ? agentStationIds : []}
            routeOrigin={location}
            routeDestination={routeTarget || (selectedMapStation ? { latitude: selectedMapStation.latitude, longitude: selectedMapStation.longitude } : null)}
            cameraTarget={cameraTarget}
            isTruncated={hasMore}
          />
          <div className="map-legend"><span><i className="legend-dot available" />Còn trống</span><span><i className="legend-dot busy" />Đang bận</span><span><i className="legend-dot full" />Hết chỗ</span></div>
          {selected && <StationDetail station={selected} available={available} availabilityKnown={availabilityKnown} total={connectors.length} maxPower={maxPower} preferred={selected.id === user?.preferred_station_id} route={selectedVerifiedOffer || selected} offer={selectedVerifiedOffer} canConfirm={Boolean(selectedVerifiedOffer)} busy={busy} routing={String(routingStationId) === String(selected.id)} onNavigate={() => selectStation(selected, { navigate: true })} onConfirm={confirmProposal} onClose={closeStationDetail} />}
          <div className={`map-overlay-stack${sheetExpanded ? " sheet-expanded" : ""}`}>
            {agentStations.length > 0 && <section className="station-list map-corner-popup recommendation-sheet"><button type="button" className="sheet-drag-handle" aria-label={sheetExpanded ? "Thu gọn danh sách" : "Mở rộng danh sách"} onTouchStart={startSheetDrag} onTouchEnd={finishSheetDrag} onClick={() => setSheetExpanded((value) => !value)} /><div className="recommendation-sticky-header"><div className="station-list-heading"><h2>Trạm trợ lý đề xuất</h2><span><small>{agentStations.length} trạm</small><button type="button" className="map-popup-close" aria-label="Đóng danh sách đề xuất" onClick={closeRecommendationMode}>×</button></span></div></div><div className="recommendation-scroll-body">{agentStations.map((station, index) => { const ports = (station.chargers || []).flatMap((charger) => charger.connectors || []); const free = ports.filter((connector) => connector.status === "available").length; const stationMaxPower = Math.max(0, ...ports.map((connector) => Number(connector.max_power_kw || 0))); return <button type="button" key={station.id} className={`station-list-item${station.id === selectedId ? " active" : ""}`} onClick={() => { setSelectedId(station.id); loadDetail(station).catch((loadError) => setError(loadError.message)); }}><span className={`station-availability${free ? "" : " full"}`}>{index + 1}</span><span><strong>{station.name}</strong><small>{formatNumber(stationMaxPower, " kW")} · {station.route_distance_km == null ? "Chưa có tuyến đường" : `${formatNumber(station.route_distance_km, " km")} · ${formatNumber(station.route_duration_minutes, " phút")}`}</small></span><span>{free}/{ports.length} cổng trống</span></button>; })}</div></section>}

            {nearbyOpen ? <section className="station-list map-corner-popup"><div className="station-list-heading"><h2>Trạm gần bạn</h2><span><small>{nearbyStations.length} trạm</small><button type="button" className="map-popup-close" aria-label="Đóng danh sách trạm gần bạn" onClick={() => setNearbyOpen(false)}>×</button></span></div>{!location && <div className="station-list-empty">Đang chờ quyền truy cập vị trí…</div>}{location && nearbyStations.length === 0 && <div className="station-list-empty">Không có trạm trong bán kính {radius} km.</div>}{nearbyStations.map((station) => { const ports = (station.chargers || []).flatMap((charger) => charger.connectors || []); const free = ports.filter((connector) => connector.status === "available").length; return <button type="button" key={station.id} className={`station-list-item${station.id === selectedId ? " active" : ""}`} onClick={() => { setSelectedId(station.id); setNearbyOpen(false); loadDetail(station).catch((loadError) => setError(loadError.message)); }}><span className={`station-availability${free ? "" : " full"}`}>{free}</span><span><strong>{station.name}</strong><small>{station.route_distance_km == null ? "Chưa có tuyến đường" : `${formatNumber(station.route_distance_km, " km")} · ${formatNumber(station.route_duration_minutes, " phút")}`}</small></span><span>{free}/{ports.length} cổng trống</span></button>; })}</section> : <button type="button" className="map-nearby-toggle" onClick={() => setNearbyOpen(true)}>Trạm gần bạn · {nearbyStations.length}</button>}
          </div>
          <MobileStationSheet
            stations={mobileStations}
            summary={mobileSheetSummary}
            expanded={sheetExpanded}
            selectedId={selectedId}
            recommendedIds={recommendationMode ? agentStationIds : []}
            recommendationMode={recommendationMode}
            onToggle={() => setSheetExpanded((value) => !value)}
            onSelect={(station) => selectStation(station)}
            onNavigate={(station) => selectStation(station, { navigate: true })}
          />
        </section>
      </div>
    </div>
  );
}

function StationDetail({ station, available, availabilityKnown, total, maxPower, preferred, route, offer, canConfirm, busy, routing, onNavigate, onConfirm, onClose }) {
  const statusLabel = station.status === "active" ? "Đang hoạt động" : station.status;
  const travelMinutes = route?.route_duration_minutes ?? route?.travel_minutes;
  const availabilityText = availabilityKnown ? `${available}/${total}` : "Chưa có dữ liệu";
  return <section className={`station-detail-card station-detail-popup${offer ? " has-offer" : ""}`}><button type="button" className="station-popup-close" aria-label="Đóng chi tiết trạm" onClick={onClose}>×</button><div className="station-detail-top"><div><span className="page-kicker">{offer ? "Trạm trợ lý đề xuất" : preferred ? "Trạm ưu tiên" : "Chi tiết trạm"}</span><h2>{station.name}</h2><p>{station.address || "Chưa cập nhật địa chỉ"}</p></div><StatusBadge status={station.status} /></div><div className="station-live-grid"><div><small>Cổng trống</small><strong className={!availabilityKnown || available ? "good" : "bad"}>{availabilityText}</strong></div><div><small>Công suất tối đa</small><strong>{formatNumber(maxPower, " kW")}</strong></div><div><small>Khoảng cách</small><strong>{route?.route_distance_km == null ? "—" : formatNumber(route.route_distance_km, " km")}</strong></div><div><small>Thời gian đi</small><strong>{travelMinutes == null ? "—" : formatNumber(travelMinutes, " phút")}</strong></div>{offer && <div><small>Chi phí dự kiến</small><strong>{offer.user_energy_fee == null ? "—" : formatNumber(offer.user_energy_fee, " đ")}</strong></div>}{offer?.expected_final_soc != null && <div><small>Mức pin dự kiến</small><strong>{formatNumber(offer.expected_final_soc, "%")}</strong></div>}</div>{offer && <div className="station-status-line">Dự kiến sạc từ {formatDateTime(offer.charging_start_at)} đến {formatDateTime(offer.completion_at)} bằng {publicEquipmentName(offer.charger_code)}, cổng số {offer.connector_number}.</div>}{offer?.is_partial_fulfillment && <div className="alert partial-charge-note">Không đủ thời gian để đạt {formatNumber(offer.requested_target_soc, "%")}. Đây là phương án sạc một phần đã được kiểm tra, dự kiến đạt khoảng {formatNumber(offer.expected_final_soc, "%")} trước giờ lấy xe.</div>}{offer && <DecisionEvidence offer={offer} /> }<div className="station-status-line"><span className={`live-dot${availabilityKnown && !available ? " busy" : ""}`} />{statusLabel} · cập nhật lúc {formatDateTime(station.updated_at)}</div>{!canConfirm && <button className="button button-secondary button-full station-directions-button" type="button" disabled={routing} onClick={onNavigate}>{routing ? "Đang lấy vị trí…" : "Chỉ đường"}</button>}{canConfirm && <button className="button button-primary button-full confirm-station" type="button" disabled={busy} onClick={onConfirm}>{busy ? "Đang kiểm tra lại dữ liệu…" : "Chọn phương án này"}</button>}</section>;
}

function DecisionEvidence({ offer }) {
  const evidenceCount = offer.evidence_refs?.length || 0;
  return <details className="decision-evidence"><summary>Vì sao trợ lý đề xuất trạm này?</summary><ul><li>Hệ thống đã tìm được lịch sạc đáp ứng các giới hạn về thời gian, công suất và tình trạng trạm.</li><li>Thời gian di chuyển theo {routingSourceLabel(offer.routing_source)} khoảng {offer.travel_minutes} phút.</li>{offer.economic_rank === 1 && <li>Phương án này được ưu tiên sau khi cân nhắc khả năng hoàn thành và tổng chi phí dự kiến.</li>}{offer.canonical_rank === 1 && <li>Đây là phương án cân bằng tốt nhất giữa thời gian di chuyển và thời điểm hoàn thành.</li>}</ul><dl><div><dt>Kết quả</dt><dd>{offer.is_partial_fulfillment ? "Sạc một phần khả thi" : "Đáp ứng yêu cầu"}</dd></div><div><dt>Kiểm tra an toàn</dt><dd>{verificationLabel(offer.verification_status)}</dd></div><div><dt>Nguồn kiểm chứng</dt><dd>{evidenceCount ? `${evidenceCount} nguồn` : "Đã ghi nhận"}</dd></div></dl><p>Đây là phương án đề xuất, chưa phải lịch đã xác nhận. Khi bạn chọn, hệ thống sẽ kiểm tra lại tình trạng mới nhất trước khi tạo lịch.</p></details>;
}

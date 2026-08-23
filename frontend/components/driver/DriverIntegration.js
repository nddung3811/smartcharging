"use client";

import { useEffect, useMemo, useState } from "react";
import { formatDriverNumber, formatMinute, runtimePhaseLabel, serviceStatusLabel, stationName } from "../../lib/driver-view-model.mjs";
import { productApi } from "../../lib/api";
import styles from "./DriverCore.module.css";

function numeric(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function deadlineMinute(value) {
  const match = /^(\d{2}):(\d{2})$/.exec(String(value || ""));
  if (!match) return null;
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (!Number.isInteger(hour) || !Number.isInteger(minute) || hour > 23 || minute > 59) return null;
  return hour * 60 + minute;
}

export function VehicleLocationSetup({ onLocationRecommendation, disabled, resetToken }) {
  const [vehicles, setVehicles] = useState([]);
  const [vehicleId, setVehicleId] = useState("");
  const [currentSoc, setCurrentSoc] = useState("20");
  const [targetSoc, setTargetSoc] = useState("80");
  const [deadline, setDeadline] = useState("18:00");
  const [derived, setDerived] = useState(null);
  const [location, setLocation] = useState(null);
  const [loadingVehicles, setLoadingVehicles] = useState(true);
  const [deriving, setDeriving] = useState(false);
  const [locating, setLocating] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoadingVehicles(true);
      try {
        const payload = await productApi("/api/product/vehicles");
        if (!active) return;
        setVehicles(Array.isArray(payload.vehicles) ? payload.vehicles : []);
        setVehicleId((current) => current || payload.vehicles?.[0]?.vehicle_id || "");
      } catch (loadError) {
        if (active) setError(loadError instanceof Error ? loadError.message : "Không thể tải danh mục xe.");
      } finally {
        if (active) setLoadingVehicles(false);
      }
    }
    load();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    setDerived(null);
    setLocation(null);
    setError("");
  }, [resetToken]);

  const selectedVehicle = useMemo(
    () => vehicles.find((vehicle) => vehicle.vehicle_id === vehicleId) || null,
    [vehicleId, vehicles],
  );

  async function derive(event) {
    event.preventDefault();
    const current = numeric(currentSoc);
    const target = numeric(targetSoc);
    if (!vehicleId || current === null || target === null) {
      setError("Chọn xe và nhập mức pin hợp lệ trước khi tạo yêu cầu sạc.");
      return;
    }
    setDeriving(true);
    setError("");
    try {
      const payload = await productApi("/api/product/vehicles/derive-request", {
        method: "POST",
        body: JSON.stringify({ vehicle_id: vehicleId, current_soc_percent: current, target_soc_percent: target, charging_mode: "DC" }),
      });
      setDerived(payload.canonical_request_input || null);
      setLocation(null);
    } catch (deriveError) {
      setDerived(null);
      setError(deriveError instanceof Error ? deriveError.message : "Không thể tạo yêu cầu sạc.");
    } finally {
      setDeriving(false);
    }
  }

  function requestLocation() {
    if (!navigator.geolocation) {
      setError("Trình duyệt này không hỗ trợ vị trí. Bạn vẫn có thể dùng yêu cầu hội thoại.");
      return;
    }
    setLocating(true);
    setError("");
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLocation({ latitude: position.coords.latitude, longitude: position.coords.longitude });
        setLocating(false);
      },
      (positionError) => {
        const message = positionError?.code === 1
          ? "Bạn đã từ chối quyền vị trí. Hãy cho phép vị trí rồi thử lại, hoặc dùng yêu cầu hội thoại."
          : "Không lấy được vị trí hiện tại. Hãy kiểm tra thiết bị/kết nối rồi thử lại.";
        setError(message);
        setLocating(false);
      },
      { enableHighAccuracy: false, timeout: 10_000, maximumAge: 60_000 },
    );
  }

  function findStations() {
    const energyDeadlineMinute = deadlineMinute(deadline);
    if (!derived || !location || energyDeadlineMinute === null) {
      setError("Nhập hạn hoàn tất hợp lệ trước khi khám phá trạm.");
      return;
    }
    onLocationRecommendation({ derived, location, vehicle: selectedVehicle, energyDeadlineMinute });
  }

  return (
    <section className={styles.vehicleSetup} aria-labelledby="vehicle-setup-title" data-testid="vehicle-location-setup">
      <div className={styles.sectionHeading}>
        <div>
          <span>XE VÀ VỊ TRÍ</span>
          <h2 id="vehicle-setup-title">Bắt đầu từ xe và vị trí hiện tại</h2>
        </div>
        <span className={styles.contextNote}>Mức pin dùng để tính nhu cầu sạc</span>
      </div>
      <form className={styles.vehicleForm} onSubmit={derive}>
        <label>
          <span>Xe / phiên bản</span>
          <select value={vehicleId} onChange={(event) => setVehicleId(event.target.value)} disabled={disabled || loadingVehicles}>
            {vehicles.map((vehicle) => <option key={vehicle.vehicle_id} value={vehicle.vehicle_id}>{vehicle.manufacturer} {vehicle.model} · {vehicle.variant}</option>)}
          </select>
        </label>
        <label>
          <span>Pin hiện tại (%)</span>
          <input type="number" min="0" max="100" step="1" value={currentSoc} onChange={(event) => setCurrentSoc(event.target.value)} disabled={disabled} required />
        </label>
        <label>
          <span>Pin mục tiêu (%)</span>
          <input type="number" min="0" max="100" step="1" value={targetSoc} onChange={(event) => setTargetSoc(event.target.value)} disabled={disabled} required />
        </label>
        <label>
          <span>Hạn hoàn tất</span>
          <input type="time" value={deadline} onChange={(event) => setDeadline(event.target.value)} disabled={disabled} required />
        </label>
        <button type="submit" disabled={disabled || loadingVehicles || deriving || !vehicleId}>{deriving ? "Đang tạo…" : "Tạo yêu cầu sạc"}</button>
      </form>
      {selectedVehicle && <p className={styles.vehicleFacts}>Dung lượng sử dụng {formatDriverNumber(selectedVehicle.battery_usable_kwh, "kWh")} · Sạc nhanh tối đa {formatDriverNumber(selectedVehicle.max_dc_charge_kw, "kW")} · {selectedVehicle.connector_dc}</p>}
      {derived && (
        <div className={styles.derivedRequest} data-testid="canonical-request">
          <strong>Nhu cầu sạc đã tính</strong>
          <span>{formatDriverNumber(derived.required_energy_kwh, "kWh")} · tối đa {formatDriverNumber(derived.max_charge_power_kw, "kW")} · {derived.connector_type}</span>
          <div className={styles.locationActions}>
            <button type="button" onClick={requestLocation} disabled={disabled || locating}>{locating ? "Đang lấy vị trí…" : "Dùng vị trí trình duyệt"}</button>
            {location && <button type="button" className={styles.primaryLocationAction} onClick={findStations} disabled={disabled}>Tìm trạm phù hợp</button>}
          </div>
          {location && <small>Đã nhận vị trí từ trình duyệt. Khoảng cách và thời gian di chuyển sẽ được tính theo đường bộ.</small>}
        </div>
      )}
      {error && <div className={styles.integrationError} role="alert">{error}</div>}
    </section>
  );
}

function coordinate(value, lower, upper) {
  if (!Number.isFinite(value) || lower === upper) return 50;
  return 12 + ((value - lower) / (upper - lower)) * 76;
}

export function LocationRecommendationMap({ locationResult, selectedStationId, onSelectStation }) {
  const candidates = locationResult?.candidates || [];
  const driver = locationResult?.driver_location;
  if (!driver || !candidates.length) return null;
  const latitudes = [driver.latitude, ...candidates.map((item) => item.latitude)].filter(Number.isFinite);
  const longitudes = [driver.longitude, ...candidates.map((item) => item.longitude)].filter(Number.isFinite);
  const minLat = Math.min(...latitudes); const maxLat = Math.max(...latitudes);
  const minLng = Math.min(...longitudes); const maxLng = Math.max(...longitudes);
  return (
    <section className={styles.locationMap} aria-labelledby="location-map-title" data-testid="location-map">
      <div className={styles.sectionHeading}><div><span>VỊ TRÍ VÀ ĐƯỜNG ĐI</span><h2 id="location-map-title">Trạm từ vị trí hiện tại</h2></div><span className={styles.contextNote}>Thời gian và khoảng cách được tính theo đường bộ</span></div>
      <div className={styles.mapCanvas} role="group" aria-label="Bản đồ vị trí hiện tại và các trạm đề xuất">
        <span className={styles.mapGrid} aria-hidden="true" />
        <span className={styles.driverMarker} style={{ left: `${coordinate(driver.longitude, minLng, maxLng)}%`, top: `${100 - coordinate(driver.latitude, minLat, maxLat)}%` }} aria-label="Vị trí hiện tại">Bạn</span>
        {candidates.map((candidate) => (
          <button key={candidate.station_id} type="button" onClick={() => onSelectStation(candidate.station_id)} className={`${styles.stationMarker} ${candidate.station_id === selectedStationId ? styles.stationMarkerSelected : ""}`} style={{ left: `${coordinate(candidate.longitude, minLng, maxLng)}%`, top: `${100 - coordinate(candidate.latitude, minLat, maxLat)}%` }} aria-pressed={candidate.station_id === selectedStationId}>
            {stationName(candidate.station_id)}
          </button>
        ))}
      </div>
    </section>
  );
}

export function ChargingLifecycle({ request, charging, onAction, busy }) {
  const session = charging?.session || null;
  const currentMinute = charging?.current_minute ?? request?.canonical_request?.arrival_minute ?? 614;
  const requiredEnergy = request?.canonical_request?.required_energy_kwh;
  const [minute, setMinute] = useState(String(currentMinute));
  const [remaining, setRemaining] = useState(session?.remaining_energy_kwh === undefined || session?.remaining_energy_kwh === null ? String(requiredEnergy ?? "") : String(session.remaining_energy_kwh));

  useEffect(() => {
    setMinute(String(session?.earliest_start_minute ?? charging?.current_minute ?? currentMinute));
    setRemaining(String(session?.remaining_energy_kwh ?? requiredEnergy ?? ""));
  }, [charging?.current_minute, currentMinute, requiredEnergy, session?.earliest_start_minute, session?.remaining_energy_kwh]);

  const proposalReady = request?.current_workflow?.stage === "ACTION_PROPOSAL_READY" && request?.proposal?.non_binding === true;
  if (!proposalReady && !charging && !["SESSION_ADMITTED", "CONNECTED_CHARGING", "CONNECTED_COMPLETE", "VEHICLE_DEPARTED"].includes(request?.status)) return null;
  const phase = session?.phase || (request?.status === "VEHICLE_DEPARTED" ? "VEHICLE_DEPARTED" : null);
  const submit = (action) => (event) => {
    event.preventDefault();
    const occurred_minute = numeric(minute);
    const remaining_energy_kwh = numeric(remaining);
    if (occurred_minute === null || (["connect", "observe", "depart", "fault"].includes(action) && remaining_energy_kwh === null)) return;
    onAction(action, { occurred_minute, ...(action === "admit" ? {} : { remaining_energy_kwh }) });
  };
  const reportFault = () => {
    const occurred_minute = numeric(minute);
    const remaining_energy_kwh = numeric(remaining);
    if (occurred_minute === null || remaining_energy_kwh === null) return;
    onAction("fault", { occurred_minute, remaining_energy_kwh });
  };
  return (
    <section className={styles.lifecycle} aria-labelledby="lifecycle-title" data-testid="charging-lifecycle">
      <div className={styles.sectionHeading}><div><span>TRẠNG THÁI PHIÊN SẠC</span><h2 id="lifecycle-title">Theo dõi phiên sạc</h2></div><span className={styles.contextNote}>Cập nhật từ hệ thống vận hành</span></div>
      {proposalReady && !charging && <div className={styles.lifecycleState}><strong>Phương án đã sẵn sàng để hệ thống vận hành xem xét</strong><p>Phương án này chưa giữ chỗ. Hệ thống vận hành sẽ kiểm tra riêng trước khi mở phiên sạc.</p><button type="button" onClick={() => onAction("admit", { occurred_minute: currentMinute })} disabled={busy}>Gửi sang hệ thống vận hành</button></div>}
      {(charging || phase) && <div className={styles.lifecycleState}>
        <dl>
          <div><dt>Trạng thái phiên sạc</dt><dd>{runtimePhaseLabel(phase)}</dd></div>
          <div><dt>Tình trạng phục vụ</dt><dd>{serviceStatusLabel(session?.service_status)}</dd></div>
          <div><dt>Bộ sạc</dt><dd>{session?.charger_id || "Đã rời"}</dd></div>
          <div><dt>Năng lượng còn lại</dt><dd>{session ? formatDriverNumber(session.remaining_energy_kwh, "kWh") : "Không có"}</dd></div>
          <div><dt>Vị trí sạc</dt><dd>{charging?.occupancy_retained ? "Xe vẫn đang sử dụng" : "Đã được giải phóng"}</dd></div>
        </dl>
        {phase === "WAITING" && <form onSubmit={submit("connect")}><label>Thời điểm ghi nhận (phút)<input type="number" min={currentMinute} value={minute} onChange={(event) => setMinute(event.target.value)} /></label><label>Năng lượng còn lại (kWh)<input type="number" min="0" step="0.001" value={remaining} onChange={(event) => setRemaining(event.target.value)} /></label><button disabled={busy}>Kết nối xe</button></form>}
        {phase === "CONNECTED_CHARGING" && <form onSubmit={submit("observe")}><label>Thời điểm ghi nhận (phút)<input type="number" min={currentMinute} value={minute} onChange={(event) => setMinute(event.target.value)} /></label><label>Năng lượng còn lại (kWh)<input type="number" min="0" step="0.001" value={remaining} onChange={(event) => setRemaining(event.target.value)} /></label><button disabled={busy}>Ghi nhận trạng thái sạc</button><button type="button" className={styles.faultAction} onClick={reportFault} disabled={busy}>Báo lỗi bộ sạc</button></form>}
        {phase === "CONNECTED_COMPLETE" && <div className={styles.occupancyNotice}><strong>Sạc điện đã hoàn tất, nhưng xe vẫn đang chiếm bộ sạc.</strong><p>Vị trí sạc chỉ được giải phóng sau khi xe rời đi.</p><form onSubmit={submit("depart")}><label>Thời điểm ghi nhận (phút)<input type="number" min={currentMinute} value={minute} onChange={(event) => setMinute(event.target.value)} /></label><input type="hidden" value={remaining} readOnly /><button disabled={busy}>Xác nhận xe rời đi</button></form></div>}
        {phase === "BLOCKED_BY_FAULT" && <p className={styles.faultLifecycle}>Phiên sạc đã bị gián đoạn do lỗi. Phương án thay thế không tự di chuyển xe.</p>}
        {phase === "VEHICLE_DEPARTED" && <p className={styles.departedLifecycle}>Xe đã rời trạm và vị trí sạc đã được giải phóng.</p>}
      </div>}
    </section>
  );
}

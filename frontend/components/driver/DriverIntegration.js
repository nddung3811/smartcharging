"use client";

import { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import { formatDriverNumber, formatMinute, runtimePhaseLabel, serviceStatusLabel } from "../../lib/driver-view-model.mjs";
import { productApi } from "../../lib/api";
import { formatDurationMinutes } from "../../lib/time-view-model.mjs";
import styles from "./DriverCore.module.css";

const DriverMap = dynamic(() => import("./DriverMap"), {
  ssr: false,
  loading: () => <div className={styles.mapLoading}>Đang tải bản đồ…</div>,
});

function numeric(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function defaultDeadline() {
  const date = new Date(Date.now() + 3 * 60 * 60 * 1000);
  date.setMinutes(Math.ceil(date.getMinutes() / 5) * 5, 0, 0);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

function deadlineDisplay(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" }).format(date);
}

function toLocalDateTimeInput(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

function folded(value) {
  return String(value || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

function clockValueToMinute(value, baseline = 0) {
  const match = /^(\d{2}):(\d{2})$/.exec(String(value || ""));
  if (!match) return null;
  const minuteOfDay = Number(match[1]) * 60 + Number(match[2]);
  const dayStart = Math.floor(Number(baseline || 0) / 1440) * 1440;
  const candidate = dayStart + minuteOfDay;
  return candidate < baseline ? candidate + 1440 : candidate;
}

export function VehicleLocationSetup({ onLocationRecommendation, disabled, resetToken, conversationDraft }) {
  const [vehicles, setVehicles] = useState([]);
  const [vehicleId, setVehicleId] = useState("");
  const [currentSoc, setCurrentSoc] = useState("20");
  const [targetSoc, setTargetSoc] = useState("80");
  const [deadline, setDeadline] = useState(defaultDeadline);
  const [derived, setDerived] = useState(null);
  const [location, setLocation] = useState(null);
  const [loadingVehicles, setLoadingVehicles] = useState(true);
  const [deriving, setDeriving] = useState(false);
  const [locating, setLocating] = useState(false);
  const [address, setAddress] = useState("");
  const [addressResults, setAddressResults] = useState([]);
  const [searchingAddress, setSearchingAddress] = useState(false);
  const [error, setError] = useState("");
  const [nowTick, setNowTick] = useState(() => Date.now());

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
    const timer = window.setInterval(() => setNowTick(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    setDerived(null);
    setLocation(null);
    setAddress("");
    setAddressResults([]);
    setDeadline(defaultDeadline());
    setError("");
  }, [resetToken]);

  const selectedVehicle = useMemo(
    () => vehicles.find((vehicle) => vehicle.vehicle_id === vehicleId) || null,
    [vehicleId, vehicles],
  );
  const deadlineHint = useMemo(() => {
    const date = new Date(deadline);
    if (Number.isNaN(date.getTime())) return null;
    const remaining = formatDurationMinutes(Math.max(0, (date.getTime() - nowTick) / 60_000));
    return `${deadlineDisplay(deadline)}${remaining ? ` · còn ${remaining}` : ""}`;
  }, [deadline, nowTick]);

  async function deriveValues(nextVehicleId, nextCurrentSoc, nextTargetSoc) {
    if (!nextVehicleId || nextCurrentSoc === null || nextTargetSoc === null) {
      setError("Chọn xe và nhập mức pin hợp lệ trước khi tạo yêu cầu sạc.");
      return false;
    }
    setDeriving(true);
    setError("");
    try {
      const payload = await productApi("/api/product/vehicles/derive-request", {
        method: "POST",
        body: JSON.stringify({ vehicle_id: nextVehicleId, current_soc_percent: nextCurrentSoc, target_soc_percent: nextTargetSoc, charging_mode: "DC" }),
      });
      setDerived(payload.canonical_request_input || null);
      setLocation(null);
      return true;
    } catch (deriveError) {
      setDerived(null);
      setError(deriveError instanceof Error ? deriveError.message : "Không thể tạo yêu cầu sạc.");
      return false;
    } finally {
      setDeriving(false);
    }
  }

  async function derive(event) {
    event.preventDefault();
    await deriveValues(vehicleId, numeric(currentSoc), numeric(targetSoc));
  }

  async function applyConversationDraft() {
    const model = folded(conversationDraft?.vehicle_model);
    const matchedVehicle = vehicles.find((vehicle) => {
      const candidate = folded(`${vehicle.model} ${vehicle.variant}`);
      return model && (candidate === model || candidate.includes(model) || model.includes(candidate));
    });
    const nextVehicleId = matchedVehicle?.vehicle_id || vehicleId;
    const nextCurrentSoc = numeric(conversationDraft?.current_soc_percent);
    const nextTargetSoc = numeric(conversationDraft?.target_soc_percent);
    const nextDeadline = toLocalDateTimeInput(conversationDraft?.deadline_at);
    if (matchedVehicle) setVehicleId(nextVehicleId);
    if (nextCurrentSoc !== null) setCurrentSoc(String(nextCurrentSoc));
    if (nextTargetSoc !== null) setTargetSoc(String(nextTargetSoc));
    if (nextDeadline) setDeadline(nextDeadline);
    if (conversationDraft?.location_text) {
      setAddress(conversationDraft.location_text);
      setAddressResults([]);
      setLocation(null);
    }
    await deriveValues(nextVehicleId, nextCurrentSoc, nextTargetSoc);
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
        setLocation({ latitude: position.coords.latitude, longitude: position.coords.longitude, source: "browser" });
        setAddressResults([]);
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

  async function searchAddress(event) {
    event.preventDefault();
    const query = address.trim();
    if (!query) {
      setError("Nhập một phần tên đường, quận hoặc tên trạm để tìm vị trí.");
      return;
    }
    if (location?.source === "address" && query === location.label) {
      findStations(location);
      return;
    }
    setSearchingAddress(true);
    setError("");
    try {
      const payload = await productApi(`/api/product/stations/search?q=${encodeURIComponent(query)}&limit=8`);
      setAddressResults(payload.locations || []);
      if (!payload.locations?.length) setError(
        ["UNAVAILABLE", "GEOCODER_UNAVAILABLE"].includes(payload.source)
          ? "Dịch vụ tìm địa chỉ chưa được cấu hình. Bạn có thể dùng vị trí trình duyệt."
          : "Chưa xác định được địa chỉ này. Hãy bổ sung quận/thành phố hoặc dùng vị trí trình duyệt."
      );
    } catch (searchError) {
      setAddressResults([]);
      setError(searchError instanceof Error ? searchError.message : "Không thể tìm địa chỉ lúc này.");
    } finally {
      setSearchingAddress(false);
    }
  }

  function chooseAddress(item) {
    const label = item.address || item.name;
    setLocation({ latitude: item.latitude, longitude: item.longitude, source: "address", label });
    setAddress(label);
    setAddressResults([]);
    setError("");
  }

  function updateAddress(value) {
    setAddress(value);
    setAddressResults([]);
    if (location?.source === "address" && value.trim() !== location.label) setLocation(null);
  }

  function findStations(nextLocation = location) {
    const deadlineDate = new Date(deadline);
    if (!derived || !nextLocation || !deadline || Number.isNaN(deadlineDate.getTime()) || deadlineDate <= new Date()) {
      setError("Nhập hạn hoàn tất hợp lệ trước khi khám phá trạm.");
      return;
    }
    onLocationRecommendation({ derived, location: nextLocation, vehicle: selectedVehicle, energyDeadlineAt: deadline });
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
      {conversationDraft && (
        <div className={styles.rememberedRequest} data-testid="remembered-request">
          <div>
            <strong>P-036 đã hiểu yêu cầu</strong>
            <span>
              {[conversationDraft.vehicle_model, conversationDraft.current_soc_percent && conversationDraft.target_soc_percent ? `${conversationDraft.current_soc_percent}% → ${conversationDraft.target_soc_percent}%` : null, conversationDraft.deadline, conversationDraft.location_text].filter(Boolean).join(" · ")}
            </span>
          </div>
          <button type="button" onClick={applyConversationDraft} disabled={disabled || loadingVehicles || deriving}>
            {deriving ? "Đang tính…" : "Dùng thông tin này"}
          </button>
        </div>
      )}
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
          <input type="datetime-local" value={deadline} onChange={(event) => setDeadline(event.target.value)} disabled={disabled} required />
          {deadlineHint && <small className={styles.deadlineHint}>{deadlineHint}</small>}
        </label>
        <button type="submit" disabled={disabled || loadingVehicles || deriving || !vehicleId}>{deriving ? "Đang tính…" : "Tính nhu cầu sạc"}</button>
      </form>
      {selectedVehicle && <p className={styles.vehicleFacts}>Dung lượng sử dụng {formatDriverNumber(selectedVehicle.battery_usable_kwh, "kWh")} · Sạc nhanh tối đa {formatDriverNumber(selectedVehicle.max_dc_charge_kw, "kW")} · {selectedVehicle.connector_dc}</p>}
      {derived && (
        <div className={styles.derivedRequest} data-testid="canonical-request">
          <strong>Nhu cầu sạc đã tính</strong>
          <span>{formatDriverNumber(derived.required_energy_kwh, "kWh")} · tối đa {formatDriverNumber(derived.max_charge_power_kw, "kW")} · {derived.connector_type}</span>
          <div className={styles.locationActions}>
            <button type="button" onClick={requestLocation} disabled={disabled || locating}>{locating ? "Đang lấy vị trí…" : "Dùng vị trí trình duyệt"}</button>
            {location?.source === "browser" && <button type="button" className={styles.primaryLocationAction} onClick={() => findStations()} disabled={disabled}>Tìm trạm phù hợp</button>}
          </div>
          <form className={styles.addressSearch} onSubmit={searchAddress}>
            <label htmlFor="driver-address">Hoặc nhập khu vực / địa chỉ</label>
            <div><input id="driver-address" value={address} onChange={(event) => updateAddress(event.target.value)} placeholder="Ví dụ: Hoàng Mai, Láng Hạ…" disabled={disabled} /><button disabled={disabled || searchingAddress}>{searchingAddress ? "Đang tìm…" : location?.source === "address" ? "Tìm trạm theo địa chỉ" : "Tìm địa chỉ"}</button></div>
          </form>
          {addressResults.length > 0 && <ul className={styles.addressResults}>{addressResults.map((item) => <li key={item.station_id}><button type="button" onClick={() => chooseAddress(item)}><strong>{item.name}</strong><span>{item.address || "Chưa có địa chỉ chi tiết"}</span></button></li>)}</ul>}
          {location && <small>{location.source === "address" ? `Đã chọn ${location.label}.` : "Đã nhận vị trí từ trình duyệt."} Khoảng cách và thời gian di chuyển sẽ được tính theo đường bộ.</small>}
        </div>
      )}
      {error && <div className={styles.integrationError} role="alert">{error}</div>}
    </section>
  );
}

export function LocationRecommendationMap({ locationResult, selectedStationId, onSelectStation }) {
  const candidates = locationResult?.candidates || [];
  const driver = locationResult?.driver_location;
  if (!driver || !candidates.length) return null;
  return (
    <section className={styles.locationMap} aria-labelledby="location-map-title" data-testid="location-map">
      <div className={styles.mapHeading}>
        <div><span>BẢN ĐỒ TRẠM SẠC</span><h2 id="location-map-title">Trạm quanh vị trí của bạn</h2></div>
        <strong>{candidates.length} trạm</strong>
      </div>
      <DriverMap driver={driver} candidates={candidates} selectedStationId={selectedStationId} onSelectStation={onSelectStation} />
      <div className={styles.mapLegend}><span><i className={styles.driverLegend} />Vị trí của bạn</span><span><i className={styles.stationLegend} />Trạm sạc</span></div>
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
  const updateMinuteFromClock = (event) => {
    const value = clockValueToMinute(event.target.value, currentMinute);
    if (value !== null) setMinute(String(value));
  };
  const minuteInput = formatMinute(numeric(minute)) || "";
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
        {phase === "WAITING" && <form onSubmit={submit("connect")}><label>Thời điểm ghi nhận<input type="time" value={minuteInput} onChange={updateMinuteFromClock} /></label><label>Năng lượng còn lại (kWh)<input type="number" min="0" step="0.001" value={remaining} onChange={(event) => setRemaining(event.target.value)} /></label><button disabled={busy}>Kết nối xe</button></form>}
        {phase === "CONNECTED_CHARGING" && <form onSubmit={submit("observe")}><label>Thời điểm ghi nhận<input type="time" value={minuteInput} onChange={updateMinuteFromClock} /></label><label>Năng lượng còn lại (kWh)<input type="number" min="0" step="0.001" value={remaining} onChange={(event) => setRemaining(event.target.value)} /></label><button disabled={busy}>Ghi nhận trạng thái sạc</button><button type="button" className={styles.faultAction} onClick={reportFault} disabled={busy}>Báo lỗi bộ sạc</button></form>}
        {phase === "CONNECTED_COMPLETE" && <div className={styles.occupancyNotice}><strong>Sạc điện đã hoàn tất, nhưng xe vẫn đang chiếm bộ sạc.</strong><p>Vị trí sạc chỉ được giải phóng sau khi xe rời đi.</p><form onSubmit={submit("depart")}><label>Thời điểm ghi nhận<input type="time" value={minuteInput} onChange={updateMinuteFromClock} /></label><input type="hidden" value={remaining} readOnly /><button disabled={busy}>Xác nhận xe rời đi</button></form></div>}
        {phase === "BLOCKED_BY_FAULT" && <p className={styles.faultLifecycle}>Phiên sạc đã bị gián đoạn do lỗi. Phương án thay thế không tự di chuyển xe.</p>}
        {phase === "VEHICLE_DEPARTED" && <p className={styles.departedLifecycle}>Xe đã rời trạm và vị trí sạc đã được giải phóng.</p>}
      </div>}
    </section>
  );
}

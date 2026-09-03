"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import { api } from "@/lib/api/domain";
import { formatDateTime, STATUS_LABELS } from "@/lib/format";
import { geocodeAddress } from "@/lib/geocoding";
import { locationFromPosition } from "@/lib/location";

function defaultDeadline() {
  const value = new Date(Date.now() + 2 * 60 * 60 * 1000);
  value.setMinutes(Math.ceil(value.getMinutes() / 5) * 5, 0, 0);
  const local = new Date(value.getTime() - value.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

function defaultTargetSoc(currentSoc) {
  return Number(currentSoc) >= 80 ? "100" : "80";
}

function deadlineParts(deadline) {
  const [date = "", time = "00:00"] = deadline.split("T");
  const [hourText = "0", minute = "00"] = time.split(":");
  const hour24 = Number(hourText);
  return { date, hour: String(hour24 % 12 || 12), minute, period: hour24 >= 12 ? "PM" : "AM" };
}

function updateDeadlineValue(deadline, field, value) {
  const parts = { ...deadlineParts(deadline), [field]: value };
  let hour = Number(parts.hour) % 12;
  if (parts.period === "PM") hour += 12;
  return `${parts.date}T${String(hour).padStart(2, "0")}:${parts.minute}`;
}

function deadlineFromInputs(deadline, hourInput, minuteInput, period) {
  const date = deadlineParts(deadline).date;
  const hour12 = Number(hourInput);
  const minute = Number(minuteInput);
  if (!date || !Number.isInteger(hour12) || hour12 < 1 || hour12 > 12) return null;
  if (!Number.isInteger(minute) || minute < 0 || minute > 59) return null;
  let hour = hour12 % 12;
  if (period === "PM") hour += 12;
  return `${date}T${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

function boundedTimeInput(value, max) {
  const digits = value.replace(/\D/g, "").slice(0, 2);
  if (!digits) return "";
  return String(Math.min(Number(digits), max)).padStart(digits.length, "0");
}

function browserLocation() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("Trình duyệt không hỗ trợ xác định vị trí."));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => resolve(locationFromPosition(position)),
      () => reject(new Error("Không thể lấy vị trí. Hãy cấp quyền hoặc nhập địa chỉ.")),
      { enableHighAccuracy: true, maximumAge: 30_000, timeout: 12_000 },
    );
  });
}

export function ChargingRequestForm({ open, onClose, onRecommended, triggerRef }) {
  const router = useRouter();
  const [vehicles, setVehicles] = useState([]);
  const [vehiclesLoading, setVehiclesLoading] = useState(false);
  const [vehiclesError, setVehiclesError] = useState("");
  const [latestRequest, setLatestRequest] = useState(null);
  const [form, setForm] = useState({
    vehicleId: "",
    currentSoc: "",
    targetSoc: "80",
    deadline: defaultDeadline(),
    address: "",
  });
  const [deadlineTime, setDeadlineTime] = useState(() => deadlineParts(defaultDeadline()));
  const [location, setLocation] = useState(null);
  const [addressCandidate, setAddressCandidate] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const idempotencyKey = useRef(null);
  const dialogRef = useRef(null);
  const closeButtonRef = useRef(null);
  const previousFocusRef = useRef(null);
  const closeRef = useRef(onClose);

  useEffect(() => {
    closeRef.current = onClose;
  }, [onClose]);

  const load = useCallback(async () => {
    setVehiclesLoading(true);
    setVehiclesError("");
    const [vehicleResult, requestResult] = await Promise.allSettled([
      api.vehicles(), api.chargingRequests({ limit: 10 }),
    ]);
    if (vehicleResult.status === "fulfilled") {
      const vehicleItems = vehicleResult.value;
      setVehicles(vehicleItems);
      const storedVehicle = localStorage.getItem("smartcharging:selected-vehicle");
      const selected = vehicleItems.find((item) => item.id === storedVehicle)
        || vehicleItems[0];
      if (selected) {
        setForm((current) => ({
          ...current,
          vehicleId: selected.id,
          currentSoc: String(selected.current_soc ?? ""),
          targetSoc: defaultTargetSoc(selected.current_soc),
        }));
      }
    } else {
      setVehicles([]);
      setVehiclesError(vehicleResult.reason?.message || "Không thể tải danh sách xe.");
    }
    if (requestResult.status === "fulfilled") {
      setLatestRequest(requestResult.value[0] || null);
    }
    try {
      const storedLocation = JSON.parse(
        localStorage.getItem("smartcharging:last-location") || "null",
      );
      if (storedLocation?.latitude != null && storedLocation?.longitude != null) {
        setLocation({ ...storedLocation, label: "Vị trí trình duyệt gần nhất" });
      }
    } catch {
      // Invalid optional client cache is ignored.
    }
    setVehiclesLoading(false);
  }, []);

  useEffect(() => {
    if (!open) return;
    setError("");
    load().catch((loadError) => {
      setVehiclesLoading(false);
      setVehiclesError(loadError.message);
    });
  }, [load, open]);

  useEffect(() => {
    if (!open) return undefined;
    previousFocusRef.current = document.activeElement;
    const trigger = triggerRef?.current;
    const body = document.body;
    const originalOverflow = body.style.overflow;
    const originalPaddingRight = body.style.paddingRight;
    const scrollbarWidth = window.innerWidth - document.documentElement.clientWidth;
    body.style.overflow = "hidden";
    if (scrollbarWidth > 0 && document.documentElement.clientWidth > 0) {
      body.style.paddingRight = `${scrollbarWidth}px`;
    }

    const focusDialog = () => closeButtonRef.current?.focus();
    const frame = window.requestAnimationFrame(focusDialog);
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab" || !dialogRef.current) return;
      const focusable = [...dialogRef.current.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      )].filter((element) => !element.hasAttribute("hidden"));
      if (!focusable.length) {
        event.preventDefault();
        dialogRef.current.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && (document.activeElement === first || !dialogRef.current.contains(document.activeElement))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      window.cancelAnimationFrame(frame);
      document.removeEventListener("keydown", onKeyDown);
      body.style.overflow = originalOverflow;
      body.style.paddingRight = originalPaddingRight;
      const focusTarget = trigger || previousFocusRef.current;
      // A backdrop click can move focus after React unmounts the dialog. Schedule
      // restoration after that native click completes.
      window.requestAnimationFrame(() => {
        if (focusTarget?.isConnected) focusTarget.focus();
      });
    };
  }, [open, triggerRef]);

  const selectedVehicle = useMemo(
    () => vehicles.find((item) => item.id === form.vehicleId) || null,
    [form.vehicleId, vehicles],
  );
  const selectedDeadline = deadlineParts(form.deadline);

  function updateVehicle(vehicleId) {
    const selected = vehicles.find((item) => item.id === vehicleId);
    setForm((current) => ({
      ...current,
      vehicleId,
      currentSoc: String(selected?.current_soc ?? ""),
      targetSoc: defaultTargetSoc(selected?.current_soc),
    }));
  }

  function updateCurrentSoc(currentSoc) {
    setForm((current) => ({
      ...current,
      currentSoc,
      targetSoc: defaultTargetSoc(currentSoc),
    }));
  }

  async function locate() {
    setBusy(true);
    setError("");
    try {
      const resolved = await browserLocation();
      const next = { ...resolved, label: "Vị trí hiện tại" };
      setLocation(next);
      setAddressCandidate(null);
      localStorage.setItem("smartcharging:last-location", JSON.stringify(resolved));
      localStorage.removeItem("smartcharging:location-denied");
      window.dispatchEvent(new CustomEvent("smartcharging:location-updated", { detail: resolved }));
    } catch (locationError) {
      setError(locationError.message);
    } finally {
      setBusy(false);
    }
  }

  async function findAddress() {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const candidate = await geocodeAddress(form.address, location);
      if (!candidate) {
        setAddressCandidate(null);
        setMessage("Không tìm thấy địa chỉ phù hợp. Hãy thử mô tả chi tiết hơn.");
        return;
      }
      setAddressCandidate(candidate);
    } catch (geocodeError) {
      setAddressCandidate(null);
      setError(geocodeError.message);
    } finally {
      setBusy(false);
    }
  }

  function confirmAddress() {
    if (!addressCandidate) return;
    const observed = {
      ...addressCandidate,
      accuracy_m: null,
      observed_at: new Date().toISOString(),
    };
    setLocation(observed);
    localStorage.setItem("smartcharging:last-location", JSON.stringify(observed));
    window.dispatchEvent(new CustomEvent("smartcharging:location-updated", { detail: observed }));
    setAddressCandidate(null);
  }

  function addVehicle() {
    router.push("/dashboard/vehicles?return_to=charging-request");
  }

  async function submit(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    const currentSoc = Number(form.currentSoc);
    const targetSoc = Number(form.targetSoc);
    const deadline = deadlineFromInputs(
      form.deadline,
      deadlineTime.hour,
      deadlineTime.minute,
      deadlineTime.period,
    );
    if (!deadline) return setError("Hãy nhập giờ từ 1 đến 12 và phút từ 00 đến 59.");
    const departure = new Date(deadline);
    if (!selectedVehicle) return setError("Hãy chọn xe cần sạc.");
    if (!Number.isFinite(currentSoc) || !Number.isFinite(targetSoc) || targetSoc <= currentSoc) {
      return setError("Pin mục tiêu phải lớn hơn pin hiện tại.");
    }
    if (!Number.isFinite(departure.getTime()) || departure <= new Date()) {
      return setError("Hạn hoàn tất phải nằm trong tương lai.");
    }
    if (location?.latitude == null || location?.longitude == null) {
      return setError("Hãy dùng vị trí trình duyệt hoặc xác nhận một địa chỉ.");
    }

    setBusy(true);
    try {
      idempotencyKey.current ||= crypto.randomUUID();
      const request = await api.createChargingRequest({
        vehicle_id: selectedVehicle.id,
        current_soc: currentSoc,
        target_soc: targetSoc,
        earliest_start_time: new Date().toISOString(),
        departure_time: departure.toISOString(),
        charge_immediately: false,
        origin_latitude: location.latitude,
        origin_longitude: location.longitude,
        location_accuracy_m: location.accuracy_m ?? null,
        location_observed_at: location.observed_at || new Date().toISOString(),
        max_search_radius_km: 10,
        note: location.label ? `Vị trí đã xác nhận: ${location.label}` : null,
        source: "form",
      }, idempotencyKey.current);
      setLatestRequest(request);
      const recommendation = await api.recommendChargingRequest(request.id);
      idempotencyKey.current = null;
      if (!recommendation.offers?.length) {
        setMessage(recommendation.grounded_message || "Chưa tìm được phương án phù hợp.");
        return;
      }
      onRecommended({ request, recommendation });
      onClose();
    } catch (submitError) {
      setError(submitError.message);
    } finally {
      setBusy(false);
    }
  }

  if (!open) return null;
  return (
    <div className="request-form-backdrop" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <section ref={dialogRef} className="request-form-dialog" role="dialog" aria-modal="true" aria-labelledby="charging-request-title" tabIndex="-1">
        <header>
          <div><span className="overline">NHU CẦU SẠC</span><h2 id="charging-request-title">Lập kế hoạch sạc</h2></div>
          <button ref={closeButtonRef} type="button" className="icon-button request-form-close" aria-label="Đóng biểu mẫu" onClick={onClose}>×</button>
        </header>
        {latestRequest && <p className="request-durable-state">Yêu cầu gần nhất: <strong>{STATUS_LABELS[latestRequest.status] || "Đang xử lý"}</strong> · hạn {formatDateTime(latestRequest.departure_time)}</p>}
        {error && <div className="alert alert-error" role="alert">{error}</div>}
        {message && <div className="alert">{message}</div>}
        {vehiclesLoading && <div className="request-form-vehicle-state" role="status">Đang tải danh sách xe…</div>}
        {vehiclesError && <div className="request-form-vehicle-state request-form-vehicle-error" role="alert"><p>Không thể tải danh sách xe.</p><small>{vehiclesError}</small><button type="button" className="button button-secondary" onClick={load}>Tải lại</button></div>}
        {!vehiclesLoading && !vehiclesError && vehicles.length === 0 && <section className="request-form-vehicle-state"><h3>Bạn chưa thêm xe</h3><p>Hãy thêm xe trước để hệ thống dùng đúng khả năng sạc của xe.</p><button type="button" className="button button-primary" onClick={addVehicle}>Thêm xe ngay</button></section>}
        {!vehiclesLoading && !vehiclesError && vehicles.length > 0 && <form onSubmit={submit}>
          <label>Xe<select value={form.vehicleId} onChange={(event) => updateVehicle(event.target.value)} required>{vehicles.map((vehicle) => <option key={vehicle.id} value={vehicle.id}>{vehicle.vehicle_model?.display_name || vehicle.license_plate || "Xe điện"}</option>)}</select></label>
          <div className="request-form-grid">
            <label>Pin hiện tại (%)<input type="number" min="0" max="99" step="0.1" value={form.currentSoc} onChange={(event) => updateCurrentSoc(event.target.value)} required /></label>
            <label>Pin mục tiêu (%)<input type="number" min="1" max="100" step="0.1" value={form.targetSoc} onChange={(event) => setForm((current) => ({ ...current, targetSoc: event.target.value }))} required /></label>
          </div>
          <fieldset className="request-deadline-field"><legend>Hoàn tất trước</legend><div className="request-deadline-inputs"><input aria-label="Ngày hoàn tất" type="date" value={selectedDeadline.date} onChange={(event) => setForm((current) => ({ ...current, deadline: updateDeadlineValue(current.deadline, "date", event.target.value) }))} required /><div className="request-time-input"><input aria-label="Giờ hoàn tất" inputMode="numeric" pattern="[0-9]*" maxLength="2" value={deadlineTime.hour} onFocus={(event) => event.currentTarget.select()} onChange={(event) => setDeadlineTime((current) => ({ ...current, hour: boundedTimeInput(event.target.value, 12) }))} onBlur={() => setDeadlineTime((current) => ({ ...current, hour: Number(current.hour) >= 1 ? current.hour : "1" }))} required /><span aria-hidden="true">:</span><input aria-label="Phút hoàn tất" inputMode="numeric" pattern="[0-9]*" maxLength="2" value={deadlineTime.minute} onFocus={(event) => event.currentTarget.select()} onChange={(event) => setDeadlineTime((current) => ({ ...current, minute: boundedTimeInput(event.target.value, 59) }))} onBlur={() => setDeadlineTime((current) => ({ ...current, minute: current.minute === "" ? "00" : current.minute.padStart(2, "0") }))} required /></div><select aria-label="AM hoặc PM" value={deadlineTime.period} onChange={(event) => setDeadlineTime((current) => ({ ...current, period: event.target.value }))}><option value="AM">AM</option><option value="PM">PM</option></select></div></fieldset>
          <fieldset><legend>Vị trí xuất phát</legend><button type="button" className="button button-secondary" disabled={busy} onClick={locate}>Dùng vị trí hiện tại</button>{location && <p className="location-confirmed">✓ {location.label || "Đã xác nhận tọa độ"}</p>}<div className="address-row"><label>Hoặc nhập địa chỉ/khu vực<input value={form.address} onChange={(event) => { setForm((current) => ({ ...current, address: event.target.value })); setAddressCandidate(null); }} placeholder="Ví dụ: quanh Hoàng Mai, Hà Nội" /></label><button type="button" className="button button-secondary" disabled={busy || form.address.trim().length < 3} onClick={findAddress}>Tìm</button></div>{addressCandidate && <div className="address-candidate"><span>{addressCandidate.label}</span><button type="button" className="button button-secondary" onClick={confirmAddress}>Dùng địa điểm này</button></div>}</fieldset>
          <div className="form-actions"><button type="button" className="button button-quiet" onClick={onClose}>Hủy</button><button className="button button-primary" disabled={busy || !vehicles.length}>{busy ? "Đang kiểm tra…" : "Tìm phương án"}</button></div>
        </form>}
      </section>
    </div>
  );
}

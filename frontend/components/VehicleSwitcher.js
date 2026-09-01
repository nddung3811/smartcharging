"use client";

import Image from "next/image";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { NavIcon } from "@/components/Icons";
import { api } from "@/lib/api/domain";
import { VISIBLE_SESSION_STATUSES } from "@/lib/charging-session";
import { estimatedVehicleRangeKm } from "@/lib/charging-page";
import { isVehicleTriggerVisible } from "@/lib/vehicle-switcher";
import { vehicleImage } from "@/lib/vehicle-image";

export function VehicleSwitcher({ enabled }) {
  const pathname = usePathname();
  const [vehicles, setVehicles] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [open, setOpen] = useState(false);
  const [collapsing, setCollapsing] = useState(false);
  const promptedRef = useRef(false);

  const load = useCallback(async () => {
    if (!enabled) return;
    const [vehicleItems, sessionItems] = await Promise.all([
      api.vehicles(),
      api.mySessions().catch(() => []),
    ]);
    setVehicles(vehicleItems);
    setSessions(sessionItems);
    const stored = localStorage.getItem("smartcharging:selected-vehicle") || "";
    const valid = vehicleItems.some((item) => item.id === stored);
    if (valid) {
      setSelectedId(stored);
      promptedRef.current = true;
    } else if (vehicleItems.length && !promptedRef.current) {
      setSelectedId(vehicleItems[0].id);
      setOpen(true);
      promptedRef.current = true;
    }
  }, [enabled]);

  useEffect(() => { load().catch(() => {}); }, [load]);
  useEffect(() => {
    const refresh = () => load().catch(() => {});
    window.addEventListener("smartcharging:vehicle-soc-updated", refresh);
    return () => window.removeEventListener("smartcharging:vehicle-soc-updated", refresh);
  }, [load]);
  useEffect(() => {
    const openPicker = () => {
      const stored = localStorage.getItem("smartcharging:selected-vehicle") || "";
      if (vehicles.some((item) => item.id === stored)) setSelectedId(stored);
      setOpen(true);
    };
    window.addEventListener("smartcharging:open-vehicle-picker", openPicker);
    return () => window.removeEventListener("smartcharging:open-vehicle-picker", openPicker);
  }, [vehicles]);
  useEffect(() => {
    if (!open) return undefined;
    const previousFocus = document.activeElement;
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const closeOnEscape = (event) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("keydown", closeOnEscape);
      document.body.style.overflow = originalOverflow;
      window.requestAnimationFrame(() => previousFocus?.isConnected && previousFocus.focus());
    };
  }, [open]);
  useEffect(() => {
    if (!enabled) return undefined;
    const timer = setInterval(() => load().catch(() => {}), 5000);
    return () => clearInterval(timer);
  }, [enabled, load]);

  const selected = vehicles.find((item) => item.id === selectedId) || null;
  const session = sessions.find(
    (item) => item.vehicle_id === selectedId
      && VISIBLE_SESSION_STATUSES.has(item.status),
  );
  const soc = Math.max(
    0,
    Math.min(100, Number(session?.current_soc ?? selected?.current_soc ?? 0)),
  );
  const modelName = selected?.vehicle_model?.display_name || "Chọn xe";

  function close() {
    setOpen(false);
    setCollapsing(false);
  }

  function confirm() {
    if (!selectedId) return;
    localStorage.setItem("smartcharging:selected-vehicle", selectedId);
    window.dispatchEvent(new CustomEvent("smartcharging:vehicle-selected", {
      detail: { vehicleId: selectedId },
    }));
    setCollapsing(true);
    setTimeout(close, 320);
  }

  if (!enabled || !vehicles.length) return null;
  return (
    <>
      {selected && isVehicleTriggerVisible(pathname) && (
        <button
          type="button"
          className={`selected-vehicle-chip${session ? " is-charging" : ""}`}
          style={{ "--vehicle-soc": `${soc * 3.6}deg` }}
          onClick={() => setOpen(true)}
          aria-label={`Xe đang chọn: ${modelName}`}
        >
          <span>
            <Image
              src={vehicleImage(selected)}
              alt=""
              width={96}
              height={54}
            />
          </span>
          <small>{session ? `${Math.round(soc)}%` : modelName}</small>
        </button>
      )}
      {open && (
        <div
          className={`vehicle-picker-overlay${collapsing ? " is-collapsing" : ""}`}
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) close();
          }}
        >
          <section className="vehicle-picker-dialog" role="dialog" aria-modal="true" aria-label="Chọn xe đang sử dụng">
            <span className="vehicle-picker-handle" aria-hidden="true" />
            <header className="vehicle-picker-header">
              <h2>Chọn xe</h2>
              <button type="button" className="vehicle-picker-close" onClick={close} aria-label="Đóng"><NavIcon name="close" /></button>
            </header>
            <div className="vehicle-picker-list" role="radiogroup" aria-label="Danh sách xe">
              {vehicles.map((vehicle, index) => {
                const vehicleSession = sessions.find((item) => item.vehicle_id === vehicle.id && VISIBLE_SESSION_STATUSES.has(item.status));
                const vehicleSoc = Math.max(0, Math.min(100, Number(vehicleSession?.current_soc ?? vehicle.current_soc ?? 0)));
                const range = estimatedVehicleRangeKm(vehicle, vehicleSoc);
                const active = vehicle.id === selectedId;
                return <button
                  key={vehicle.id}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  className={`vehicle-picker-row${active ? " selected" : ""}`}
                  onClick={() => setSelectedId(vehicle.id)}
                >
                  <Image src={vehicleImage(vehicle)} alt="" width={112} height={64} />
                  <span className="vehicle-picker-row-copy">
                    <strong>{vehicle.vehicle_model?.display_name || vehicle.license_plate || "Xe điện"}{index === 0 && <small>Mặc định</small>}</strong>
                    <span>{Math.round(vehicleSoc)}%{range == null ? "" : ` · ~${range} km`}</span>
                  </span>
                  <i aria-hidden="true">{active ? "✓" : ""}</i>
                </button>;
              })}
            </div>
            <button type="button" className="button button-primary vehicle-picker-confirm" disabled={!selectedId} onClick={confirm}>Sử dụng xe này</button>
          </section>
        </div>
      )}
    </>
  );
}

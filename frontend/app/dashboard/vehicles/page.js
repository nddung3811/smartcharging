"use client";

import Image from "next/image";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { LoadingBlock } from "@/components/AsyncState";
import { VehicleCarousel } from "@/components/VehicleCarousel";
import { api } from "@/lib/api/domain";
import { formatDateTime, formatNumber } from "@/lib/format";
import { vehicleImage } from "@/lib/vehicle-image";
import { isValidLicensePlate } from "@/lib/license-plate";

const emptyForm = { vehicle_model_id: "", license_plate: "" };

export default function VehiclesPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const startedReturnFlow = useRef(false);
  const [items, setItems] = useState(null);
  const [models, setModels] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [plateError, setPlateError] = useState("");
  const [socEditing, setSocEditing] = useState("");
  const [socValue, setSocValue] = useState("");
  const [socError, setSocError] = useState("");
  const [socBusy, setSocBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [vehicles, catalog] = await Promise.all([
        api.vehicles(),
        api.vehicleModels(),
      ]);
      setItems(vehicles);
      setModels(catalog);
    } catch (loadError) {
      setError(loadError.message);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (startedReturnFlow.current || searchParams.get("return_to") !== "charging-request" || !models?.length) return;
    startedReturnFlow.current = true;
    setEditing("");
    setForm({ ...emptyForm, vehicle_model_id: models[0].id });
    setShow(true);
    setPlateError("");
  }, [models, searchParams]);

  function startAdding() {
    setEditing("");
    setForm({ ...emptyForm, vehicle_model_id: models[0]?.id || "" });
    setShow(true);
    setPlateError("");
  }

  function edit(vehicle) {
    setEditing(vehicle.id);
    setForm({
      vehicle_model_id: vehicle.vehicle_model_id,
      license_plate: vehicle.license_plate || "",
      is_active: vehicle.is_active,
    });
    setShow(true);
  }

  function cancel() {
    setShow(false);
    setEditing("");
    setForm(emptyForm);
    setPlateError("");
  }

  async function submit(event) {
    event.preventDefault();
    if (!isValidLicensePlate(form.license_plate)) {
      setPlateError("Biển số cần đúng định dạng, ví dụ 30A-123.45.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const personal = { license_plate: form.license_plate.trim().toUpperCase() };
      if (editing) {
        await api.updateVehicle(editing, { ...personal, is_active: form.is_active });
      } else {
        const created = await api.createVehicle({
          ...personal,
          vehicle_model_id: form.vehicle_model_id,
        });
        if (searchParams.get("return_to") === "charging-request") {
          localStorage.setItem("smartcharging:selected-vehicle", created.id);
          localStorage.setItem("smartcharging:resume-charging-request-form", "1");
          router.push("/dashboard");
          return;
        }
      }
      cancel();
      await load();
    } catch (submitError) {
      const plateValidationError = Array.isArray(submitError.details)
        && submitError.details.some((item) => item.loc?.includes("license_plate"));
      if (plateValidationError) {
        setPlateError("Biển số cần đúng định dạng, ví dụ 30A-123.45.");
      } else {
        setError(submitError.message);
      }
    } finally {
      setBusy(false);
    }
  }

  function startSocUpdate(vehicle) {
    setSocEditing(vehicle.id);
    setSocValue(vehicle.current_soc == null ? "" : String(vehicle.current_soc));
    setSocError("");
  }

  function cancelSocUpdate() {
    setSocEditing("");
    setSocValue("");
    setSocError("");
  }

  async function submitSoc(event, vehicleId) {
    event.preventDefault();
    const currentSoc = Number(socValue);
    if (!Number.isFinite(currentSoc) || currentSoc < 0 || currentSoc > 100) {
      setSocError("Mức pin phải nằm trong khoảng từ 0 đến 100%.");
      return;
    }
    setSocBusy(true);
    setSocError("");
    try {
      const updated = await api.updateVehicleSoc(vehicleId, { current_soc: currentSoc });
      cancelSocUpdate();
      await load();
      window.dispatchEvent(new CustomEvent("smartcharging:vehicle-soc-updated", {
        detail: { vehicleId: updated.id, currentSoc: updated.current_soc },
      }));
    } catch (updateError) {
      setSocError(updateError.message || "Không thể cập nhật mức pin.");
    } finally {
      setSocBusy(false);
    }
  }

  if (!items || !models) return <LoadingBlock />;
  const carouselItems = editing
    ? models.filter((model) => model.id === form.vehicle_model_id)
    : models;

  return (
    <>
      <header className="page-header">
        <div>
          <span className="overline">GARAGE</span>
          <h1>Xe của tôi</h1>
          <p>Chọn xe hiện tại ở trung tâm, hoặc chạm vào xe bên cạnh để chuyển mẫu.</p>
        </div>
        <button className="button button-primary" onClick={startAdding}>+ Thêm xe</button>
      </header>
      {error && <div className="alert alert-error">{error}</div>}
      {show && (
        <form className="card form-card vehicle-selector-form" onSubmit={submit}>
          <div className="card-header">
            <h2>{editing ? "Chỉnh sửa xe" : "Chọn mẫu xe"}</h2>
          </div>
          <VehicleCarousel
            items={carouselItems}
            value={form.vehicle_model_id}
            onChange={(vehicleModelId) => {
              if (!editing) {
                setForm((current) => ({ ...current, vehicle_model_id: vehicleModelId }));
              }
            }}
            showLicensePlate
            licensePlate={form.license_plate}
            onLicensePlateChange={(licensePlate) => {
              setForm((current) => ({ ...current, license_plate: licensePlate }));
              setPlateError("");
            }}
            licensePlateError={plateError}
            onLicensePlateBlur={() => {
              if (!isValidLicensePlate(form.license_plate)) {
                setPlateError("Biển số cần đúng định dạng, ví dụ 30A-123.45.");
                return false;
              }
              return true;
            }}
          />
          <div className="form-actions">
            <button type="button" className="button button-quiet" onClick={cancel}>Hủy</button>
            <button className="button button-primary" disabled={busy || !form.vehicle_model_id || !form.license_plate.trim()}>
              {busy ? "Đang lưu…" : "Lưu xe"}
            </button>
          </div>
        </form>
      )}
      <div className="vehicle-grid" style={{ marginTop: 18 }}>
        {items.map((vehicle) => (
          <article className="card vehicle-garage-card" key={vehicle.id}>
            <div className="vehicle-garage-visual">
              <Image
                src={vehicleImage(vehicle)}
                alt={vehicle.vehicle_model.display_name}
                width={520}
                height={300}
              />
              <div className="vehicle-garage-info">
                <h3>{vehicle.vehicle_model.display_name}</h3>
                <p>{vehicle.license_plate || "Chưa có biển số"}</p>
                <div className="vehicle-garage-specs">
                  <span>Pin <strong>{formatNumber(vehicle.battery_capacity_kwh, " kWh")}</strong></span>
                  <span>DC <strong>{formatNumber(vehicle.vehicle_model.max_dc_power_kw, " kW")}</strong></span>
                  <span>SoC <strong>{formatNumber(vehicle.current_soc, "%")}</strong></span>
                </div>
              </div>
            </div>
            <div className="vehicle-garage-actions">
              <button
                type="button"
                className="button button-secondary button-compact vehicle-garage-edit"
                onClick={() => edit(vehicle)}
              >
                Chỉnh sửa
              </button>
              <button
                type="button"
                className="button button-secondary button-compact vehicle-garage-soc"
                onClick={() => startSocUpdate(vehicle)}
              >
                Cập nhật pin
              </button>
            </div>
            {socEditing === vehicle.id && (
              <form className="vehicle-soc-editor" onSubmit={(event) => submitSoc(event, vehicle.id)}>
                <div>
                  <label htmlFor={`vehicle-soc-${vehicle.id}`}>Mức pin hiện tại (%)</label>
                  <p>
                    Giá trị gần nhất: {formatNumber(vehicle.current_soc, "%")}
                    {vehicle.soc_observed_at ? ` · ${formatDateTime(vehicle.soc_observed_at)}` : ""}
                  </p>
                </div>
                <input
                  id={`vehicle-soc-${vehicle.id}`}
                  type="number"
                  inputMode="decimal"
                  min="0"
                  max="100"
                  step="0.01"
                  value={socValue}
                  onChange={(event) => { setSocValue(event.target.value); setSocError(""); }}
                  aria-describedby={socError ? `vehicle-soc-error-${vehicle.id}` : undefined}
                  autoFocus
                />
                <small>Chỉ cập nhật mức pin bạn đang quan sát khi xe không trong phiên sạc.</small>
                {socError && <div id={`vehicle-soc-error-${vehicle.id}`} className="alert alert-error">{socError}</div>}
                <div className="vehicle-soc-actions">
                  <button type="button" className="button button-quiet" onClick={cancelSocUpdate}>Hủy</button>
                  <button type="submit" className="button button-primary" disabled={socBusy}>{socBusy ? "Đang lưu…" : "Xác nhận mức pin"}</button>
                </div>
              </form>
            )}
          </article>
        ))}
      </div>
    </>
  );
}

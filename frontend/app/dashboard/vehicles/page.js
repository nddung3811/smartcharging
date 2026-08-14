"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api/domain";
import { formatNumber } from "@/lib/format";
import { LoadingBlock } from "@/components/AsyncState";

const emptyForm = { vehicle_model_id: "", license_plate: "", note: "", default_target_soc: 80 };

export default function VehiclesPage() {
  const [items, setItems] = useState(null);
  const [models, setModels] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      const [vehicles, catalog] = await Promise.all([api.vehicles(), api.vehicleModels()]);
      setItems(vehicles); setModels(catalog);
    } catch (e) { setError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const selected = useMemo(() => models?.find((item) => item.id === form.vehicle_model_id), [models, form.vehicle_model_id]);

  function edit(vehicle) {
    setEditing(vehicle.id);
    setForm({
      vehicle_model_id: vehicle.vehicle_model_id,
      license_plate: vehicle.license_plate || "", note: vehicle.note || "",
      default_target_soc: Number(vehicle.default_target_soc), is_active: vehicle.is_active,
    });
    setShow(true);
  }
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const personal = {
        license_plate: form.license_plate || null, note: form.note || null,
        default_target_soc: Number(form.default_target_soc),
      };
      if (editing) await api.updateVehicle(editing, { ...personal, is_active: form.is_active });
      else await api.createVehicle({ ...personal, vehicle_model_id: form.vehicle_model_id });
      setForm(emptyForm); setEditing(""); setShow(false); await load();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  if (!items || !models) return <LoadingBlock />;
  return <>
    <header className="page-header"><div><span className="overline">GARAGE</span><h1>Xe của tôi</h1><p>Chọn mẫu VinFast có sẵn; thông số pin và chuẩn sạc do hệ thống quản lý.</p></div><button className="button button-primary" onClick={() => { setEditing(""); setForm(emptyForm); setShow(!show); }}>+ Thêm xe</button></header>
    {error && <div className="alert alert-error">{error}</div>}
    {show && <form className="card form-card" onSubmit={submit}>
      <div className="card-header"><h2>{editing ? "Cập nhật thông tin cá nhân" : "Chọn mẫu xe"}</h2></div>
      <div className="form-grid">
        <Field label="Mẫu xe VinFast"><select disabled={Boolean(editing)} value={form.vehicle_model_id} onChange={(e) => setForm({ ...form, vehicle_model_id: e.target.value })} required><option value="">Chọn mẫu xe…</option>{models.map((model) => <option key={model.id} value={model.id}>{model.display_name}</option>)}</select></Field>
        <Field label="Biển số"><input value={form.license_plate} onChange={(e) => setForm({ ...form, license_plate: e.target.value })} /></Field>
        <Field label="SoC mục tiêu mặc định"><input type="number" min="1" max="100" value={form.default_target_soc} onChange={(e) => setForm({ ...form, default_target_soc: Number(e.target.value) })} /></Field>
        <Field label="Ghi chú"><input value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></Field>
      </div>
      {selected && <SpecCard model={selected} />}
      <div className="form-actions"><button type="button" className="button button-quiet" onClick={() => setShow(false)}>Hủy</button><button className="button button-primary" disabled={busy}>{busy ? "Đang lưu…" : "Lưu xe"}</button></div>
    </form>}
    <div className="vehicle-grid" style={{ marginTop: 18 }}>{items.map((vehicle) => <article className="card vehicle-card" key={vehicle.id}><div className="vehicle-art">◇</div><h3>{vehicle.vehicle_model.display_name}</h3><p>{vehicle.license_plate || "Chưa có biển số"}</p><div className="spec-row"><span>PIN <strong>{formatNumber(vehicle.battery_capacity_kwh, " kWh")}</strong></span><span>DC <strong>{formatNumber(vehicle.vehicle_model.max_dc_power_kw, " kW")}</strong></span><span>SOC <strong>{formatNumber(vehicle.current_soc, "%")}</strong></span></div><div className="form-actions"><button className="button button-secondary" onClick={() => edit(vehicle)}>Chỉnh sửa</button></div></article>)}</div>
  </>;
}

function SpecCard({ model }) { return <div className="catalog-spec"><strong>{model.display_name}</strong><span>Pin {formatNumber(model.battery_capacity_kwh, " kWh")}</span><span>CCS2 DC {formatNumber(model.max_dc_power_kw, " kW")}</span><span>Type 2 AC {model.max_ac_power_kw ? formatNumber(model.max_ac_power_kw, " kW") : "Không hỗ trợ"}</span><small>Thông số kỹ thuật chỉ đọc · {model.connector_types.map((v) => v.toUpperCase()).join(" / ")}</small></div>; }
function Field({ label, children }) { return <label className="form-field">{label}{children}</label>; }

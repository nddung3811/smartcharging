"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/domain";
import { formatNumber } from "@/lib/format";
import { ErrorBlock, LoadingBlock } from "@/components/AsyncState";

const initialForm = {name:"",license_plate:"",battery_capacity_kwh:60,max_charging_power_kw:11,connector_type:"type_2",default_target_soc:80,charging_efficiency:.9};

export default function VehiclesPage() {
  const [vehicles,setVehicles]=useState(null); const [form,setForm]=useState(initialForm); const [show,setShow]=useState(false); const [error,setError]=useState(null); const [saving,setSaving]=useState(false);
  const load=useCallback(async()=>{try{setVehicles(await api.vehicles());setError(null);}catch(e){setError(e);}},[]);
  useEffect(()=>{load();},[load]);
  async function submit(event){event.preventDefault();setSaving(true);setError(null);try{await api.createVehicle(form);setForm(initialForm);setShow(false);await load();}catch(e){setError(e);}finally{setSaving(false);}}
  if(!vehicles&&!error)return <LoadingBlock/>;
  return <><header className="page-header"><div><span className="overline">GARAGE</span><h1>Xe của tôi</h1><p>Quản lý cấu hình pin và khả năng sạc của phương tiện.</p></div><button className="button button-primary" onClick={()=>setShow(!show)}>+ Thêm xe</button></header>
    {error&&<div className="alert alert-error">{error.message}</div>}
    {show&&<form className="card form-card" onSubmit={submit}><div className="card-header"><h2>Đăng ký phương tiện</h2></div><div className="form-grid">
      <Field label="Tên xe"><input value={form.name} onChange={e=>setForm({...form,name:e.target.value})} placeholder="My EV"/></Field><Field label="Biển số"><input value={form.license_plate} onChange={e=>setForm({...form,license_plate:e.target.value})} placeholder="30E-123.45"/></Field>
      <Field label="Dung lượng pin (kWh)"><input type="number" min="1" step=".1" value={form.battery_capacity_kwh} onChange={e=>setForm({...form,battery_capacity_kwh:Number(e.target.value)})} required/></Field><Field label="Công suất sạc tối đa (kW)"><input type="number" min="1" step=".1" value={form.max_charging_power_kw} onChange={e=>setForm({...form,max_charging_power_kw:Number(e.target.value)})} required/></Field>
      <Field label="Chuẩn kết nối"><select value={form.connector_type} onChange={e=>setForm({...form,connector_type:e.target.value})}><option value="type_2">Type 2</option><option value="ccs2">CCS2</option><option value="chademo">CHAdeMO</option><option value="gb_t">GB/T</option><option value="other">Khác</option></select></Field><Field label="SoC mục tiêu mặc định (%)"><input type="number" min="1" max="100" value={form.default_target_soc} onChange={e=>setForm({...form,default_target_soc:Number(e.target.value)})}/></Field>
    </div><div className="form-actions"><button type="button" className="button button-quiet" onClick={()=>setShow(false)}>Hủy</button><button className="button button-primary" disabled={saving}>{saving?"Đang lưu…":"Lưu phương tiện"}</button></div></form>}
    {!vehicles?.length?<div className="card empty-state"><span className="empty-icon">◇</span><h3>Bạn chưa đăng ký xe</h3><p>Thêm xe để bắt đầu lập lịch sạc thông minh.</p></div>:<div className="vehicle-grid">{vehicles.map(v=><article className="card vehicle-card" key={v.id}><div className="vehicle-art">◇</div><h3>{v.name||"Xe điện"}</h3><p>{v.license_plate||"Chưa có biển số"} · {v.connector_type.toUpperCase()}</p><div className="spec-row"><span>PIN <strong>{formatNumber(v.battery_capacity_kwh," kWh")}</strong></span><span>SẠC <strong>{formatNumber(v.max_charging_power_kw," kW")}</strong></span></div></article>)}</div>}
  </>;
}
function Field({label,children}){return <label className="form-field">{label}{children}</label>}

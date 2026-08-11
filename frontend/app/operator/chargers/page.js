"use client";

import { useCallback,useEffect,useState } from "react";
import { api } from "@/lib/api/domain";
import { formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";

const initial={code:"",name:"",connector_type:"type_2",max_power_kw:11,location:""};
export default function ChargersPage(){
  const [items,setItems]=useState(null),[form,setForm]=useState(initial),[show,setShow]=useState(false),[error,setError]=useState(""),[busy,setBusy]=useState("");
  const load=useCallback(()=>api.allChargers().then(setItems).catch(e=>setError(e.message)),[]);useEffect(()=>{load();},[load]);
  async function create(e){e.preventDefault();setBusy("create");try{await api.createCharger({...form,name:form.name||null,location:form.location||null});setForm(initial);setShow(false);await load();}catch(e){setError(e.message);}finally{setBusy("");}}
  async function status(item,value){setBusy(item.id);try{await api.updateChargerStatus(item.id,{status:value,current_power_kw:value==="charging"?item.current_power_kw:0});await load();}catch(e){setError(e.message);}finally{setBusy("");}}
  async function toggle(item){setBusy(item.id);try{await api.updateCharger(item.id,{is_enabled:!item.is_enabled});await load();}catch(e){setError(e.message);}finally{setBusy("");}}
  if(!items)return <LoadingBlock/>;return <><header className="page-header"><div><span className="overline">INFRASTRUCTURE</span><h1>Quản lý bộ sạc</h1><p>Tạo, bật/tắt và cập nhật trạng thái vận hành charger.</p></div><button className="button button-primary" onClick={()=>setShow(!show)}>+ Thêm charger</button></header>{error&&<div className="alert alert-error">{error}</div>}{show&&<form className="card form-card" onSubmit={create}><div className="form-grid"><Field label="Mã"><input value={form.code} onChange={e=>setForm({...form,code:e.target.value})} required/></Field><Field label="Tên"><input value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/></Field><Field label="Công suất tối đa"><input type="number" min="1" step=".1" value={form.max_power_kw} onChange={e=>setForm({...form,max_power_kw:Number(e.target.value)})}/></Field><Field label="Vị trí"><input value={form.location} onChange={e=>setForm({...form,location:e.target.value})}/></Field></div><div className="form-actions"><button className="button button-primary" disabled={busy==="create"}>Lưu charger</button></div></form>}<div className="vehicle-grid" style={{marginTop:18}}>{items.map(c=><article className="card vehicle-card" key={c.id}><div className="vehicle-art">↯</div><div className="card-header"><div><h3>{c.name||c.code}</h3><p>{c.code} · {c.location||"Chưa đặt vị trí"}</p></div><StatusBadge status={c.status}/></div><div className="spec-row"><span>CÔNG SUẤT <strong>{formatNumber(c.max_power_kw," kW")}</strong></span><span>{c.is_enabled?"ĐANG BẬT":"ĐÃ TẮT"}</span></div><div className="form-actions"><select value={c.status} disabled={busy===c.id} onChange={e=>status(c,e.target.value)}><option value="available">Available</option><option value="offline">Offline</option><option value="faulted">Faulted</option><option value="reserved">Reserved</option><option value="charging">Charging</option></select><button className="button button-secondary" disabled={busy===c.id} onClick={()=>toggle(c)}>{c.is_enabled?"Vô hiệu hóa":"Kích hoạt"}</button></div></article>)}</div></>;
}
function Field({label,children}){return <label className="form-field">{label}{children}</label>}

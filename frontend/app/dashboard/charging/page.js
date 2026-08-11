"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/domain";
import { localDateTimeToIso, formatDateTime } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { ScheduleCard } from "@/components/ScheduleCard";
import { LoadingBlock } from "@/components/AsyncState";

export default function ChargingPage(){
  const [vehicles,setVehicles]=useState(null),[requests,setRequests]=useState([]),[schedule,setSchedule]=useState(null),[error,setError]=useState(""),[saving,setSaving]=useState(false);
  const [form,setForm]=useState({vehicle_id:"",current_soc:35,target_soc:90,departure_time:"",note:""});
  const load=useCallback(async()=>{const [v,r]=await Promise.all([api.vehicles(),api.requests()]);setVehicles(v);setRequests(r);setForm(old=>({...old,vehicle_id:old.vehicle_id||v[0]?.id||""}));},[]);
  useEffect(()=>{load().catch(e=>setError(e.message));},[load]);
  async function submit(event){event.preventDefault();setSaving(true);setError("");setSchedule(null);try{const created=await api.createRequest({...form,earliest_start_time:new Date().toISOString(),departure_time:localDateTimeToIso(form.departure_time),source:"form"});const optimized=await api.optimizeRequest(created.id,crypto.randomUUID());setSchedule(optimized);await load();}catch(e){setError(e.message);}finally{setSaving(false);}}
  async function cancel(id){try{await api.cancelRequest(id);await load();}catch(e){setError(e.message);}}
  if(!vehicles)return <LoadingBlock/>;
  return <><header className="page-header"><div><span className="overline">SMART CHARGING</span><h1>Tạo yêu cầu sạc</h1><p>Cho chúng tôi biết mục tiêu; optimizer sẽ tìm khung giờ phù hợp.</p></div></header>
    {error&&<div className="alert alert-error" role="alert">{error}</div>}
    <div className="panel-grid"><form className="card form-card" onSubmit={submit}><div className="card-header"><h2>Thông tin hành trình</h2><span className="overline">01 / 02</span></div>
      {!vehicles.length?<div className="empty-state"><h3>Chưa có phương tiện</h3><p>Hãy thêm xe trước khi tạo yêu cầu.</p></div>:<div className="form-grid">
        <label className="form-field full">Phương tiện<select value={form.vehicle_id} onChange={e=>setForm({...form,vehicle_id:e.target.value})}>{vehicles.map(v=><option key={v.id} value={v.id}>{v.name||v.license_plate||v.id}</option>)}</select></label>
        <label className="form-field">Pin hiện tại (%)<input type="number" min="0" max="99" value={form.current_soc} onChange={e=>setForm({...form,current_soc:Number(e.target.value)})} required/></label>
        <label className="form-field">Pin mục tiêu (%)<input type="number" min="1" max="100" value={form.target_soc} onChange={e=>setForm({...form,target_soc:Number(e.target.value)})} required/></label>
        <label className="form-field full">Cần xe trước<input type="datetime-local" value={form.departure_time} onChange={e=>setForm({...form,departure_time:e.target.value})} required/></label>
        <label className="form-field full">Ghi chú<textarea rows="3" value={form.note} onChange={e=>setForm({...form,note:e.target.value})} placeholder="Tùy chọn"/></label>
      </div>}
      <div className="form-actions"><button className="button button-primary" disabled={saving||!vehicles.length}>{saving?"Đang tạo và tối ưu…":"Tạo yêu cầu & tối ưu →"}</button></div>
    </form><div>{schedule?<ScheduleCard schedule={schedule}/>:<section className="card empty-state"><span className="empty-icon">↯</span><h3>Lịch tối ưu sẽ xuất hiện tại đây</h3><p>Hệ thống tính theo pin, công suất xe, charger, biểu giá và tải lưới.</p></section>}</div></div>
    <section className="card" style={{marginTop:18}}><div className="card-header"><h2>Lịch sử yêu cầu</h2><small>{requests.length} yêu cầu</small></div>{!requests.length?<div className="empty-state">Chưa có yêu cầu nào.</div>:<div className="data-list">{requests.slice(0,10).map(r=><div className="data-row" key={r.id}><span><strong>{r.current_soc}% → {r.target_soc}%</strong><small>{r.source}</small></span><span><small>Cần trước</small>{formatDateTime(r.departure_time)}</span><StatusBadge status={r.status}/><span>{["pending","waiting","scheduled"].includes(r.status)&&<button className="button button-quiet" onClick={()=>cancel(r.id)}>Hủy</button>}</span></div>)}</div>}</section>
  </>;
}

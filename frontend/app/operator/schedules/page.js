"use client";

import { useCallback,useEffect,useState } from "react";
import { api } from "@/lib/api/domain";
import { formatDateTime,formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";

export default function ScheduleQueuePage(){
  const [items,setItems]=useState(null),[error,setError]=useState(""),[busy,setBusy]=useState("");
  const load=useCallback(()=>api.schedules().then(setItems).catch(e=>setError(e.message)),[]);
  useEffect(()=>{load();},[load]);
  async function confirm(item){setBusy(item.id);setError("");try{await api.updateScheduleStatus(item.id,"confirmed");await load();}catch(e){setError(e.message);}finally{setBusy("");}}
  async function start(item){setBusy(item.id);setError("");try{await api.startScheduleSession(item.id);await load();}catch(e){setError(e.message);}finally{setBusy("");}}
  if(!items)return <LoadingBlock/>;
  return <><header className="page-header"><div><span className="overline">SCHEDULE QUEUE</span><h1>Duyệt và khởi chạy lịch</h1><p>Xác nhận chỉ duyệt kế hoạch. Để chuyển sang đang sạc, bấm “Tạo session & bắt đầu”.</p></div><button className="button button-secondary" onClick={load}>↻ Làm mới</button></header>{error&&<div className="alert alert-error">{error}</div>}<section className="card">{!items.length?<div className="empty-state">Không có lịch trong hàng đợi.</div>:<div className="data-list">{items.map(item=><div className="data-row" key={item.id}><span><strong>{formatDateTime(item.planned_start_time)} → {formatDateTime(item.planned_end_time)}</strong><small>{formatNumber(item.expected_energy_kwh," kWh")} · Charger {item.charger_id.slice(0,8)}</small></span><StatusBadge status={item.status}/><span><small>SoC dự kiến</small>{item.expected_final_soc}%</span><span>{item.status==="proposed"&&<button className="button button-primary" disabled={busy===item.id} onClick={()=>confirm(item)}>Xác nhận</button>}{item.status==="confirmed"&&<button className="button button-secondary" disabled={busy===item.id} onClick={()=>start(item)}>Tạo session & bắt đầu</button>}</span></div>)}</div>}</section></>;
}

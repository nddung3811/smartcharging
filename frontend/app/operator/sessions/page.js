"use client";

import { useState } from "react";
import { api } from "@/lib/api/domain";
import { useOperatorData } from "@/features/operator/useOperatorData";
import { formatDateTime,formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";

const actions={starting:[["Bắt đầu sạc","charging"],["Dừng","stopped"]],charging:[["Tạm dừng","paused"],["Hoàn tất","completed"],["Dừng","stopped"]],paused:[["Tiếp tục","charging"],["Dừng","stopped"]]};

export default function SessionsPage(){
  const {data,loading,error,refresh}=useOperatorData();
  const [busy,setBusy]=useState(""),[actionError,setActionError]=useState("");
  async function transition(session,status){setBusy(session.id+status);setActionError("");try{await api.updateSession(session.id,{status});await refresh();}catch(e){setActionError(e.message);}finally{setBusy("");}}
  if(loading)return <LoadingBlock/>;
  return <><header className="page-header"><div><span className="overline">REALTIME SESSIONS</span><h1>Điều khiển phiên sạc</h1><p>Bắt đầu, tạm dừng, tiếp tục hoặc kết thúc session theo transition nghiệp vụ.</p></div><button className="button button-secondary" onClick={refresh}>↻ Làm mới</button></header>{(error||actionError)&&<div className="alert alert-error">{actionError||error.message}</div>}<section className="card">{!data.sessions.length?<div className="empty-state">Không có phiên sạc hoạt động.</div>:<div className="data-list">{data.sessions.map(s=><div className="session-row" key={s.id}><div><span className="overline">SESSION {s.id.slice(0,8)}</span><h3>{formatNumber(s.current_power_kw," kW")}</h3><small>Bắt đầu {formatDateTime(s.started_at)}</small></div><div className="session-energy"><small>Năng lượng đã cấp</small><strong>{formatNumber(s.delivered_energy_kwh," kWh")}</strong><span className="power-bar"><i style={{width:`${Math.min(Number(s.delivered_energy_kwh)*3,100)}%`}}/></span></div><div className="session-controls"><StatusBadge status={s.status}/>{(actions[s.status]||[]).map(([label,status])=><button key={status} className={`button ${status==="stopped"?"button-danger":"button-secondary"}`} disabled={Boolean(busy)} onClick={()=>transition(s,status)}>{busy===s.id+status?"Đang xử lý…":label}</button>)}</div></div>)}</div>}</section></>;
}

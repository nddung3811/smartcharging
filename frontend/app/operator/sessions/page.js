"use client";

import { useState } from "react";
import { api } from "@/lib/api/domain";
import { useOperatorData } from "@/features/operator/useOperatorData";
import { formatDateTime,formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";

const actions={charging:[["Tạm dừng","paused"],["Dừng khẩn cấp","stopped"]],paused:[["Tiếp tục","charging"],["Dừng khẩn cấp","stopped"]]};

export default function SessionsPage(){
  const {data,loading,error,refresh}=useOperatorData();
  const [busy,setBusy]=useState(""),[actionError,setActionError]=useState("");
  async function transition(session,status){setBusy(session.id+status);setActionError("");try{await api.updateSession(session.id,{status});await refresh();}catch(e){setActionError(e.message);}finally{setBusy("");}}
  async function finish(session){setBusy(session.id+"finish");setActionError("");try{await api.unplugSession(session.id,{event_id:crypto.randomUUID(),occurred_at:new Date().toISOString()});await refresh();}catch(e){setActionError(e.message);}finally{setBusy("");}}
  if(loading)return <LoadingBlock/>;
  // Tải hỏng thì loading đã tắt nhưng data vẫn null, mà phần thân đọc thẳng
  // data.sessions — không chặn ở đây là cả trang trắng vì lỗi JavaScript.
  if(!data)return <><div className="alert alert-error">{error?.message||"Không tải được dữ liệu phiên sạc."}</div><button className="button button-secondary" type="button" onClick={refresh}>↻ Thử lại</button></>;
  return <><header className="page-header"><div><span className="overline">REALTIME SESSIONS</span><h1>Giám sát phiên sạc</h1><p>Phiên tự bắt đầu khi xe cắm. Operator chỉ giám sát hoặc xử lý tình huống khẩn cấp.</p></div><button className="button button-secondary" onClick={refresh}>↻ Làm mới</button></header>{(error||actionError)&&<div className="alert alert-error">{actionError||error.message}</div>}<section className="card">{!data.sessions.length?<div className="empty-state">Không có xe đang chiếm cổng sạc.</div>:<div className="data-list">{data.sessions.map(s=><div className="session-row" key={s.id}><div><span className="overline">SESSION {s.id.slice(0,8)}</span><h3>{formatNumber(s.current_soc,"%")}</h3><small>{s.plugged_at?`Cắm lúc ${formatDateTime(s.plugged_at)}`:"Chưa cắm · chờ lịch"}</small></div><div className="session-energy"><small>Năng lượng · tổng tạm tính</small><strong>{formatNumber(s.delivered_energy_kwh," kWh")} · {formatNumber(s.actual_cost," đ")}</strong><span className="power-bar"><i style={{width:`${Math.min(Number(s.current_soc),100)}%`}}/></span></div><div className="session-controls"><StatusBadge status={s.status}/>{(actions[s.status]||[]).map(([label,status])=><button key={status} className={`button ${status==="stopped"?"button-danger":"button-secondary"}`} disabled={Boolean(busy)} onClick={()=>transition(s,status)}>{busy===s.id+status?"Đang xử lý…":label}</button>)}{s.plugged_at&&["starting","charge_finished","stopped","failed"].includes(s.status)&&<button className="button button-danger" disabled={Boolean(busy)} onClick={()=>finish(s)}>{busy===s.id+"finish"?"Đang trả trụ…":"Rút sạc / trả trụ"}</button>}</div></div>)}</div>}</section></>;
}

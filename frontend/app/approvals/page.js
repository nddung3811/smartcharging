"use client";

import { useCallback,useEffect,useState } from "react";
import { api } from "@/lib/api/domain";
import { useAuth } from "@/components/providers/AuthProvider";
import { formatDateTime } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";

const labels={reduce_power:"Giảm công suất",pause_charging:"Tạm dừng sạc",stop_charging:"Dừng phiên sạc",reschedule:"Lập lại lịch"};
export default function ApprovalsPage(){
  const {user}=useAuth(),operatorMode=["operator","admin"].includes(user?.role);
  const [items,setItems]=useState(null),[error,setError]=useState(""),[busy,setBusy]=useState("");
  const load=useCallback(()=>{const request=operatorMode?api.allPendingApprovals():api.pendingApprovals();return request.then(setItems).catch(e=>setError(e.message));},[operatorMode]);
  useEffect(()=>{load();const timer=setInterval(load,5000);return()=>clearInterval(timer);},[load]);
  async function decide(id,status){setBusy(id);try{await api.decideApproval(id,status,"Quyết định từ Approval Center");await load();}catch(e){setError(e.message);}finally{setBusy("");}}
  if(!items)return <LoadingBlock/>;
  return <><header className="page-header"><div><span className="overline">HUMAN IN THE LOOP</span><h1>{operatorMode?"Giám sát phê duyệt":"Trung tâm phê duyệt"}</h1><p>{operatorMode?"Operator theo dõi các action nhạy cảm đang chờ resident quyết định; operator không phê duyệt thay resident.":"Bạn quyết định các action nhạy cảm trước khi hệ thống thực thi."}</p></div><span className="status-badge"><span className="status-dot"/>{items.length} đang chờ</span></header>{error&&<div className="alert alert-error">{error}</div>}{!items.length?<section className="card empty-state">Không có yêu cầu đang chờ.</section>:<div className="approval-list">{items.map(item=><article className="card approval-row" key={item.id}><div className="approval-icon">!</div><div><div className="card-header"><div><span className="overline">{item.requested_by}</span><h2>{labels[item.action_type]||item.action_type}</h2></div><StatusBadge status={item.status}/></div><p>{item.reason}</p><div className="approval-detail"><span>Resident <strong>{item.user_id.slice(0,8)}</strong></span><span>Tạo lúc <strong>{formatDateTime(item.created_at)}</strong></span></div><pre className="proposal">{JSON.stringify(item.proposed_value,null,2)}</pre>{operatorMode?<p className="muted">Đang chờ resident sở hữu yêu cầu approve hoặc reject.</p>:<div className="approval-actions"><button className="button button-primary" disabled={busy===item.id} onClick={()=>decide(item.id,"approved")}>Đồng ý</button><button className="button button-danger" disabled={busy===item.id} onClick={()=>decide(item.id,"rejected")}>Từ chối</button></div>}</div></article>)}</div>}</>;
}

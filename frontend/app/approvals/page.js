"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/domain";
import { formatDateTime } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { ErrorBlock, LoadingBlock } from "@/components/AsyncState";

const actionLabels={reduce_power:"Giảm công suất",pause_charging:"Tạm dừng sạc",stop_charging:"Dừng phiên sạc",reschedule:"Lập lại lịch",change_charger:"Đổi bộ sạc",accept_partial_charge:"Chấp nhận sạc một phần"};
export default function ApprovalsPage(){
  const [items,setItems]=useState(null),[error,setError]=useState(null),[busy,setBusy]=useState(null);
  const load=useCallback(async()=>{try{setItems(await api.pendingApprovals());setError(null);}catch(e){setError(e);}},[]);
  useEffect(()=>{load();const timer=setInterval(load,5000);return()=>clearInterval(timer);},[load]);
  async function decide(id,status){setBusy(id);try{await api.decideApproval(id,status,"Quyết định từ Approval Center");await load();}catch(e){setError(e);}finally{setBusy(null);}}
  if(!items&&!error)return <LoadingBlock/>; if(error&&!items)return <ErrorBlock error={error} onRetry={load}/>;
  return <><header className="page-header"><div><span className="overline">HUMAN IN THE LOOP</span><h1>Trung tâm phê duyệt</h1><p>Không hành động nhạy cảm nào được thực hiện khi chưa có quyết định của bạn.</p></div><span className="status-badge"><span className="status-dot"/>{items.length} đang chờ</span></header>
    {error&&<div className="alert alert-error">{error.message}</div>}
    {!items.length?<section className="card empty-state"><span className="empty-icon">✓</span><h3>Không có yêu cầu đang chờ</h3><p>Mọi quyết định đã được xử lý.</p></section>:<div className="approval-list">{items.map(item=><article className="card approval-row" key={item.id}><div className="approval-icon">!</div><div><div className="card-header"><div><span className="overline">{item.requested_by}</span><h2>{actionLabels[item.action_type]||item.action_type}</h2></div><StatusBadge status={item.status}/></div><p>{item.reason}</p><div className="approval-detail"><span>Tạo lúc <strong>{formatDateTime(item.created_at)}</strong></span>{item.expires_at&&<span>Hết hạn <strong>{formatDateTime(item.expires_at)}</strong></span>}</div><pre className="proposal">{JSON.stringify(item.proposed_value,null,2)}</pre><div className="approval-actions"><button className="button button-primary" disabled={busy===item.id} onClick={()=>decide(item.id,"approved")}>Đồng ý</button><button className="button button-danger" disabled={busy===item.id} onClick={()=>decide(item.id,"rejected")}>Từ chối</button></div></div></article>)}</div>}
  </>;
}

"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/domain";
import { formatDateTime } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";

const statusHelp = {
  pending: "Đã nhận yêu cầu, chưa có lịch.",
  scheduled: "Đã lập lịch tối ưu, chưa bắt đầu phiên sạc.",
  waiting: "Session đã được tạo và đang chờ thiết bị bắt đầu.",
  charging: "Xe đang nhận điện thực tế.",
};

export default function ChargingPage(){
  const [requests,setRequests]=useState(null),[error,setError]=useState("");
  const load=useCallback(()=>api.requests().then(setRequests).catch(e=>setError(e.message)),[]);
  useEffect(()=>{load();},[load]);
  if(!requests)return <LoadingBlock/>;
  return <><header className="page-header"><div><span className="overline">AI SMART CHARGING</span><h1>Yêu cầu và lịch sạc</h1><p>Mọi thao tác tạo, tối ưu, hủy hoặc điều chỉnh đều được thực hiện qua AI Assistant.</p></div><Link href="/chat" className="button button-primary">Mở AI Assistant →</Link></header>
    {error&&<div className="alert alert-error">{error}</div>}
    <section className="card status-guide"><div className="card-header"><h2>Ý nghĩa trạng thái</h2></div><div className="status-guide-grid">{Object.entries(statusHelp).map(([status,text])=><div key={status}><StatusBadge status={status}/><p>{text}</p></div>)}</div></section>
    <section className="card" style={{marginTop:18}}><div className="card-header"><h2>Lịch sử yêu cầu</h2><small>{requests.length} yêu cầu</small></div>{!requests.length?<div className="empty-state"><p>Chưa có yêu cầu nào.</p><Link href="/chat" className="text-link">Tạo bằng hội thoại →</Link></div>:<div className="data-list">{requests.slice(0,20).map(r=><div className="data-row" key={r.id}><span><strong>{r.current_soc}% → {r.target_soc}%</strong><small>{r.source}</small></span><span><small>Cần trước</small>{formatDateTime(r.departure_time)}</span><StatusBadge status={r.status}/><small>{statusHelp[r.status]||"Xem chi tiết qua AI Assistant"}</small></div>)}</div>}</section>
  </>;
}

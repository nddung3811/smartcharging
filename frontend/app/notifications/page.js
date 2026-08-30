"use client";

import { useCallback,useEffect,useState } from "react";
import { api } from "@/lib/api/domain";
import { formatDateTime } from "@/lib/format";
import { LoadingBlock } from "@/components/AsyncState";
import { deduplicateNotifications } from "@/lib/notifications";

export default function NotificationsPage(){
  const [items,setItems]=useState(null),[error,setError]=useState("");
  const load=useCallback(()=>api.notifications().then(deduplicateNotifications).then(setItems).catch(e=>setError(e.message)),[]);
  useEffect(()=>{load();},[load]);
  async function read(id){await api.markNotificationRead(id);window.dispatchEvent(new Event("smartcharging:notifications-refresh"));await load();}
  async function open(n){if(!n.is_read)await api.markNotificationRead(n.id);const conversationId=n.payload?.conversation_id;if(n.notification_type==="approval_required"&&conversationId){window.dispatchEvent(new CustomEvent("smartcharging:open-chat",{detail:{conversationId}}));window.dispatchEvent(new Event("smartcharging:notifications-refresh"));return;}await load();}
  async function readAll(){await api.markAllNotificationsRead();window.dispatchEvent(new Event("smartcharging:notifications-refresh"));await load();}
  if(!items)return <LoadingBlock/>;
  return <><header className="page-header"><div><span className="overline">INBOX</span><h1>Thông báo</h1><p>Kết quả lập lịch, phê duyệt và thay đổi phiên sạc.</p></div><button className="button button-secondary" onClick={readAll}>Đánh dấu tất cả đã đọc</button></header>{error&&<div className="alert alert-error">{error}</div>}<section className="card"><div className="data-list">{items.map(n=><div className="data-row" key={n.id}><span><strong>{n.title}</strong><small>{n.content}</small></span><span>{formatDateTime(n.created_at)}</span><span>{n.is_read?"Đã đọc":"Chưa đọc"}</span><span>{n.notification_type==="approval_required"&&n.payload?.conversation_id?<button className="button button-primary" onClick={()=>open(n)}>Mở trong chat</button>:!n.is_read&&<button className="button button-quiet" onClick={()=>read(n.id)}>Đánh dấu đã đọc</button>}</span></div>)}</div>{!items.length&&<div className="empty-state">Chưa có thông báo.</div>}</section></>;
}

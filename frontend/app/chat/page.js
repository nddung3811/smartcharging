"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api/domain";
import { formatDateTime } from "@/lib/format";
import { useChatStream } from "@/features/chat/useChatStream";
import { ApprovalCard } from "@/components/chat/ApprovalCard";

export default function ChatPage(){
  const [input,setInput]=useState(""),[conversations,setConversations]=useState([]),[stations,setStations]=useState([]),[loadingHistory,setLoadingHistory]=useState(true),[locationError,setLocationError]=useState(""); const bottomRef=useRef(null);
  const refresh=useCallback(()=>api.conversations().then(setConversations).catch(()=>{}).finally(()=>setLoadingHistory(false)),[]);
  const chat=useChatStream({onCompleted:refresh});
  const requestLocation=chat.requestLocation;
  const selectConversation=chat.selectConversation;
  useEffect(()=>{refresh();api.stations().then(setStations).catch(()=>setStations([]));requestLocation().then(()=>setLocationError("")).catch(e=>setLocationError(e.message));},[refresh,requestLocation]); useEffect(()=>{bottomRef.current?.scrollIntoView({behavior:"smooth"});},[chat.messages,chat.progress]);
  useEffect(()=>{const conversationId=new URLSearchParams(window.location.search).get("conversation_id");if(conversationId)selectConversation(conversationId).catch(()=>{});},[selectConversation]);
  function submit(event){event.preventDefault();const value=input;setInput("");chat.send(value);}
  return <div className="chat-layout"><aside className="conversation-list"><div className="conversation-head"><span className="overline">HỘI THOẠI</span><button className="icon-button" onClick={()=>chat.selectConversation(null)} title="Cuộc trò chuyện mới">＋</button></div>{loadingHistory?<p className="muted">Đang tải…</p>:conversations.length?conversations.map(c=><button key={c.id} onClick={()=>chat.selectConversation(c.id)} className={`conversation-item ${chat.conversationId===c.id?"active":""}`}><strong>{c.title||"Cuộc trò chuyện"}</strong><small>{formatDateTime(c.updated_at)}</small></button>):<p className="muted">Chưa có hội thoại.</p>}</aside>
    <section className="chat-panel"><header className="chat-header"><div><span className="assistant-avatar">✦</span><span><strong>VoltFlow Assistant</strong><small><i/> Trực tuyến · LangGraph Agent</small></span></div><button className="icon-button" onClick={chat.abort} disabled={!chat.isStreaming} title="Dừng phản hồi">■</button></header>
      <div className="message-list">{!chat.messages.length&&<div className="chat-welcome"><span>✦</span><h1>Bạn muốn sạc xe<br/>như thế nào?</h1><p>Hãy nói mục tiêu bằng ngôn ngữ tự nhiên. Tôi sẽ kiểm tra xe, lập lịch và xin xác nhận khi cần.</p><div className="prompt-grid">{["Sạc xe lên 90% trước 7 giờ sáng mai","Cho tôi xem lịch sạc hiện tại","Giảm công suất phiên sạc xuống 5 kW"].map(text=><button key={text} onClick={()=>chat.send(text)}>{text}<span>↗</span></button>)}</div></div>}
        {chat.messages.map(message=><article key={message.id} className={`message message-${message.role} ${message.status||""}`}><span className="message-role">{message.role==="user"?"BẠN":"✦ AI"}</span><div>{message.content||<span className="typing"><i/><i/><i/></span>}</div>{message.chargingScheduleId&&<Link className="button button-primary chat-schedule-link" href="/dashboard/charging">Xem lịch và chọn trạm →</Link>}{message.status==="failed"&&<small className="message-error">Phản hồi chưa hoàn tất</small>}</article>)}
        {chat.progress&&<div className="progress-line"><span className="spinner"/>{chat.progress}</div>}
        <ApprovalCard approval={chat.pendingApproval} onDecision={chat.decide} busy={chat.isStreaming}/>
        {chat.streamError&&<div className="alert alert-error">{chat.streamError}</div>}<div ref={bottomRef}/>
      </div>
      <form className="chat-composer" onSubmit={submit}><textarea rows="1" value={input} onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();e.currentTarget.form.requestSubmit();}}} placeholder="Nhập yêu cầu sạc của bạn…" disabled={chat.isStreaming}/><button className="send-button" disabled={!input.trim()||chat.isStreaming} aria-label="Gửi tin nhắn">↑</button><div className="chat-route-options"><button type="button" className="location-chip" onClick={()=>chat.requestLocation().then(()=>setLocationError("")).catch(e=>setLocationError(e.message))}>{chat.currentLocation?"⌖ Đã có vị trí":"⌖ Dùng vị trí hiện tại"}</button><label>Trạm ưu tiên<select value={chat.preferredStationId} onChange={e=>chat.setPreferredStationId(e.target.value)}><option value="">Không ưu tiên</option>{stations.map(station=><option key={station.id} value={station.id}>{station.name}</option>)}</select></label><label>Bán kính tối đa<input type="number" min="1" max="200" step="1" value={chat.maxSearchRadiusKm} onChange={e=>chat.setMaxSearchRadiusKm(Math.min(200,Math.max(1,Number(e.target.value)||1)))}/><span>km</span></label></div><small>{locationError||"Vị trí chỉ được gửi khi bạn cấp quyền để tìm trạm và tính tuyến đường."}</small></form>
    </section></div>;
}

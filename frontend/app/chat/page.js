"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api/domain";
import { formatDateTime } from "@/lib/format";
import { useChatStream } from "@/features/chat/useChatStream";
import { ApprovalCard } from "@/components/chat/ApprovalCard";

export default function ChatPage(){
  const [input,setInput]=useState(""),[conversations,setConversations]=useState([]),[loadingHistory,setLoadingHistory]=useState(true); const bottomRef=useRef(null);
  const refresh=useCallback(()=>api.conversations().then(setConversations).catch(()=>{}).finally(()=>setLoadingHistory(false)),[]);
  const chat=useChatStream({onCompleted:refresh});
  useEffect(()=>{refresh();},[refresh]); useEffect(()=>{bottomRef.current?.scrollIntoView({behavior:"smooth"});},[chat.messages,chat.progress]);
  function submit(event){event.preventDefault();const value=input;setInput("");chat.send(value);}
  return <div className="chat-layout"><aside className="conversation-list"><div className="conversation-head"><span className="overline">HỘI THOẠI</span><button className="icon-button" onClick={()=>chat.selectConversation(null)} title="Cuộc trò chuyện mới">＋</button></div>{loadingHistory?<p className="muted">Đang tải…</p>:conversations.length?conversations.map(c=><button key={c.id} onClick={()=>chat.selectConversation(c.id)} className={`conversation-item ${chat.conversationId===c.id?"active":""}`}><strong>{c.title||"Cuộc trò chuyện"}</strong><small>{formatDateTime(c.updated_at)}</small></button>):<p className="muted">Chưa có hội thoại.</p>}</aside>
    <section className="chat-panel"><header className="chat-header"><div><span className="assistant-avatar">✦</span><span><strong>VoltFlow Assistant</strong><small><i/> Trực tuyến · LangGraph Agent</small></span></div><button className="icon-button" onClick={chat.abort} disabled={!chat.isStreaming} title="Dừng phản hồi">■</button></header>
      <div className="message-list">{!chat.messages.length&&<div className="chat-welcome"><span>✦</span><h1>Bạn muốn sạc xe<br/>như thế nào?</h1><p>Hãy nói mục tiêu bằng ngôn ngữ tự nhiên. Tôi sẽ kiểm tra xe, lập lịch và xin xác nhận khi cần.</p><div className="prompt-grid">{["Sạc xe lên 90% trước 7 giờ sáng mai","Cho tôi xem lịch sạc hiện tại","Giảm công suất phiên sạc xuống 5 kW"].map(text=><button key={text} onClick={()=>chat.send(text)}>{text}<span>↗</span></button>)}</div></div>}
        {chat.messages.map(message=><article key={message.id} className={`message message-${message.role} ${message.status||""}`}><span className="message-role">{message.role==="user"?"BẠN":"✦ AI"}</span><div>{message.content||<span className="typing"><i/><i/><i/></span>}</div>{message.status==="failed"&&<small className="message-error">Phản hồi chưa hoàn tất</small>}</article>)}
        {chat.progress&&<div className="progress-line"><span className="spinner"/>{chat.progress}</div>}
        <ApprovalCard approval={chat.pendingApproval} onDecision={chat.decide} busy={chat.isStreaming}/>
        {chat.streamError&&<div className="alert alert-error">{chat.streamError}</div>}<div ref={bottomRef}/>
      </div>
      <form className="chat-composer" onSubmit={submit}><textarea rows="1" value={input} onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();e.currentTarget.form.requestSubmit();}}} placeholder="Nhập yêu cầu sạc của bạn…" disabled={chat.isStreaming}/><button className="send-button" disabled={!input.trim()||chat.isStreaming} aria-label="Gửi tin nhắn">↑</button><small>Enter để gửi · Shift + Enter để xuống dòng</small></form>
    </section></div>;
}

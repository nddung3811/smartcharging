"use client";

import { useEffect,useState } from "react";
import { api } from "@/lib/api/domain";
import { formatDateTime } from "@/lib/format";
import { LoadingBlock } from "@/components/AsyncState";

export default function AuditLogsPage(){
  const [items,setItems]=useState(null),[entityType,setEntityType]=useState(""),[entityId,setEntityId]=useState(""),[error,setError]=useState("");
  async function load(){try{const query=entityType&&entityId?new URLSearchParams({entity_type:entityType,entity_id:entityId}).toString():"";setItems(await api.auditLogs(query));}catch(e){setError(e.message);}}
  useEffect(()=>{api.auditLogs().then(setItems).catch(e=>setError(e.message));},[]);
  if(!items)return <LoadingBlock/>;
  return <><header className="page-header"><div><span className="overline">SECURITY & COMPLIANCE</span><h1>Audit logs</h1><p>Các thay đổi nghiệp vụ và hành động HITL mới nhất.</p></div></header><div className="card form-grid"><label className="form-field">Entity type<input value={entityType} onChange={e=>setEntityType(e.target.value)} placeholder="approval_request"/></label><label className="form-field">Entity ID<input value={entityId} onChange={e=>setEntityId(e.target.value)}/></label><button className="button button-secondary" onClick={load}>Lọc</button></div>{error&&<div className="alert alert-error">{error}</div>}<section className="card" style={{marginTop:18}}><div className="data-list">{items.map(log=><div className="data-row" key={log.id}><span><strong>{log.event_type}</strong><small>{log.entity_type} · {log.entity_id}</small></span><span>{log.actor_type}</span><span>{formatDateTime(log.created_at)}</span><pre className="proposal">{JSON.stringify(log.new_value||log.event_metadata||{},null,2)}</pre></div>)}</div></section></>;
}

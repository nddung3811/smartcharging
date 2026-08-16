"use client";

import { useOperatorData } from "@/features/operator/useOperatorData";
import { formatDateTime,formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";
export default function SessionsPage(){const {data,loading,error}=useOperatorData();if(loading)return <LoadingBlock/>;return <><header className="page-header"><div><span className="overline">REALTIME SESSIONS</span><h1>Phiên sạc hoạt động</h1><p>Theo dõi công suất và năng lượng đã cấp.</p></div></header>{error&&<div className="alert alert-error">{error.message}</div>}<section className="card">{!data.sessions.length?<div className="empty-state">Không có phiên sạc hoạt động.</div>:<div className="data-list">{data.sessions.map(s=><div className="session-row" key={s.id}><div><span className="overline">SESSION {s.id.slice(0,8)}</span><h3>{formatNumber(s.current_power_kw," kW")}</h3><small>Bắt đầu {formatDateTime(s.started_at)}</small></div><div className="session-energy"><small>Năng lượng đã cấp</small><strong>{formatNumber(s.delivered_energy_kwh," kWh")}</strong><span className="power-bar"><i style={{width:`${Math.min(Number(s.delivered_energy_kwh)*3,100)}%`}}/></span></div><StatusBadge status={s.status}/></div>)}</div>}</section></>}

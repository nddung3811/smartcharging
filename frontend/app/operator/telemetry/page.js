"use client";

import { useEffect,useState } from "react";
import { api } from "@/lib/api/domain";
import { formatDateTime,formatNumber } from "@/lib/format";
import { LoadingBlock } from "@/components/AsyncState";

export default function TelemetryPage(){
  const [chargers,setChargers]=useState(null),[selected,setSelected]=useState(""),[grid,setGrid]=useState([]),[records,setRecords]=useState([]),[error,setError]=useState("");
  useEffect(()=>{const end=new Date(),start=new Date(end.getTime()-86400000);Promise.all([api.allChargers(),api.gridTelemetryHistory(start.toISOString(),end.toISOString())]).then(([c,g])=>{setChargers(c);setGrid(g);setSelected(c[0]?.id||"");}).catch(e=>setError(e.message));},[]);
  useEffect(()=>{if(!selected)return;const end=new Date(),start=new Date(end.getTime()-86400000);api.chargerTelemetryHistory(selected,start.toISOString(),end.toISOString()).then(setRecords).catch(e=>setError(e.message));},[selected]);
  if(!chargers)return <LoadingBlock/>;return <><header className="page-header"><div><span className="overline">OBSERVABILITY</span><h1>Lịch sử telemetry 24 giờ</h1><p>Đối chiếu tải lưới và số đo thực tế từ từng charger.</p></div><select value={selected} onChange={e=>setSelected(e.target.value)}>{chargers.map(c=><option value={c.id} key={c.id}>{c.name||c.code}</option>)}</select></header>{error&&<div className="alert alert-error">{error}</div>}<div className="panel-grid"><section className="card"><div className="card-header"><h2>Charger telemetry</h2><small>{records.length} mẫu</small></div><div className="data-list">{records.slice(-30).reverse().map(r=><div className="data-row" key={r.id}><span><strong>{formatNumber(r.power_kw," kW")}</strong><small>{formatDateTime(r.measured_at)}</small></span><span>{formatNumber(r.energy_kwh," kWh")}</span><span>{r.soc??"—"}%</span><span>{r.status||"—"}</span></div>)}</div></section><section className="card"><div className="card-header"><h2>Grid telemetry</h2><small>{grid.length} mẫu</small></div><div className="data-list">{grid.slice(-30).reverse().map(r=><div className="data-row" style={{gridTemplateColumns:"1fr 1fr"}} key={r.id}><span><strong>{formatNumber(r.total_load_kw," kW")}</strong><small>{formatDateTime(r.measured_at)}</small></span><span>EV {formatNumber(r.ev_load_kw," kW")}</span></div>)}</div></section></div></>;
}

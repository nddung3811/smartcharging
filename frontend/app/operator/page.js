"use client";

import Link from "next/link";
import { useOperatorData } from "@/features/operator/useOperatorData";
import { formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { ErrorBlock,LoadingBlock } from "@/components/AsyncState";

export default function OperatorPage(){const {data,error,loading,refresh}=useOperatorData();if(loading)return <LoadingBlock label="Đang kết nối trung tâm điều hành…"/>;if(error&&!data)return <ErrorBlock error={error} onRetry={refresh}/>;return <><header className="page-header"><div><span className="overline">LIVE OPERATIONS</span><h1>Trung tâm điều hành</h1><p>Dữ liệu tự cập nhật mỗi 5 giây khi tab đang hoạt động.</p></div><button className="button button-secondary" onClick={refresh}>↻ Làm mới</button></header>
  <div className="dashboard-grid"><Metric label="Charger sẵn sàng" value={data.chargers.length} meta="có thể nhận lịch mới"/><Metric label="Phiên đang hoạt động" value={data.sessions.length} meta="starting / charging / paused"/><Metric label="Phê duyệt đang chờ" value={data.approvals.length} meta="cần resident quyết định"/><Metric label="Tải lưới hiện tại" value={data.telemetry?formatNumber(data.telemetry.total_load_kw," kW"):"—"} meta={data.grid?`Giới hạn ${formatNumber(data.grid.site_power_limit_kw," kW")}`:"chưa có telemetry"}/>
  <section className="card wide-card"><div className="card-header"><h2>Phiên sạc trực tiếp</h2><Link href="/operator/sessions" className="text-link">Chi tiết →</Link></div>{!data.sessions.length?<div className="empty-state">Không có phiên sạc hoạt động.</div>:<div className="data-list">{data.sessions.slice(0,6).map(s=><div className="data-row" key={s.id}><span><strong>{s.id.slice(0,8)}</strong><small>Charger {s.charger_id.slice(0,8)}</small></span><span>{formatNumber(s.current_power_kw," kW")}</span><span>{formatNumber(s.delivered_energy_kwh," kWh")}</span><StatusBadge status={s.status}/></div>)}</div>}</section>
  <section className="card narrow-card"><div className="card-header"><h2>Tình trạng lưới</h2></div><div className="grid-gauge"><strong>{data.telemetry?formatNumber(data.telemetry.total_load_kw," kW"):"—"}</strong><span>TẢI HIỆN TẠI</span></div>{data.grid&&<div className="spec-row"><span>MAX <strong>{formatNumber(data.grid.site_power_limit_kw," kW")}</strong></span><span>RESERVE <strong>{formatNumber(data.grid.reserved_power_kw," kW")}</strong></span></div>}</section></div>
  </>}
function Metric({label,value,meta}){return <article className="card metric-card"><span className="metric-label">{label}</span><div className="metric-value">{value}</div><span className="metric-meta">● {meta}</span></article>}

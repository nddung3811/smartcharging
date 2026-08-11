"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api/domain";
import { formatDateTime, formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { ErrorBlock, LoadingBlock } from "@/components/AsyncState";

export default function DashboardPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(async () => {
    setError(null);
    try {
      const [vehicles, requests, approvals, notifications] = await Promise.all([
        api.vehicles(), api.requests(), api.pendingApprovals(), api.notifications(),
      ]);
      setData({ vehicles, requests, approvals, notifications });
    } catch (exception) { setError(exception); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const activeRequests = useMemo(() => data?.requests.filter((item) => !["completed","cancelled","infeasible"].includes(item.status)) || [], [data]);
  if (!data && !error) return <LoadingBlock label="Đang tổng hợp năng lượng của bạn…"/>;
  if (error) return <ErrorBlock error={error} onRetry={load}/>;
  const latest = activeRequests[0];
  return <>
    <header className="page-header"><div><span className="overline">RESIDENT OVERVIEW</span><h1>Năng lượng trong tầm tay.</h1><p>Tổng quan phương tiện và các hoạt động sạc của bạn.</p></div><Link href="/dashboard/charging" className="button button-primary">+ Tạo yêu cầu sạc</Link></header>
    <div className="dashboard-grid">
      <Metric label="Xe đã đăng ký" value={data.vehicles.length} meta="phương tiện đang hoạt động"/>
      <Metric label="Yêu cầu hoạt động" value={activeRequests.length} meta="đang chờ hoặc đang sạc"/>
      <Metric label="Chờ phê duyệt" value={data.approvals.length} meta="cần quyết định của bạn"/>
      <Metric label="Thông báo" value={data.notifications.filter((n) => !n.is_read).length} meta="chưa đọc"/>
      <section className="card wide-card"><div className="card-header"><h2>Yêu cầu sạc gần nhất</h2><Link className="text-link" href="/dashboard/charging">Xem tất cả →</Link></div>
        {!latest ? <Empty title="Chưa có yêu cầu sạc" action="Tạo yêu cầu đầu tiên" href="/dashboard/charging"/> : <div className="data-list"><div className="data-row"><span><strong>{data.vehicles.find((v) => v.id === latest.vehicle_id)?.name || "Xe điện"}</strong><small>{latest.current_soc}% → {latest.target_soc}%</small></span><span><small>Cần trước</small>{formatDateTime(latest.departure_time)}</span><span><small>Năng lượng</small>{formatNumber(latest.required_energy_kwh," kWh")}</span><StatusBadge status={latest.status}/></div></div>}
      </section>
      <section className="card narrow-card"><div className="card-header"><h2>Xe của tôi</h2><Link className="text-link" href="/dashboard/vehicles">Quản lý →</Link></div>
        {!data.vehicles.length ? <Empty title="Chưa có xe" action="Thêm xe" href="/dashboard/vehicles"/> : data.vehicles.slice(0,2).map((vehicle) => <div className="data-row" key={vehicle.id} style={{gridTemplateColumns:"1fr auto"}}><span><strong>{vehicle.name || "Xe điện"}</strong><small>{vehicle.license_plate || vehicle.connector_type}</small></span><strong>{formatNumber(vehicle.battery_capacity_kwh," kWh")}</strong></div>)}
      </section>
    </div>
  </>;
}

function Metric({label,value,meta}) { return <article className="card metric-card"><span className="metric-label">{label}</span><div className="metric-value">{String(value).padStart(2,"0")}</div><span className="metric-meta">↗ {meta}</span></article>; }
function Empty({title,action,href}) { return <div className="empty-state"><span className="empty-icon">↯</span><h3>{title}</h3><Link className="text-link" href={href}>{action} →</Link></div>; }

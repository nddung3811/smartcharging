"use client";

import { useOperatorData } from "@/features/operator/useOperatorData";
import { formatNumber } from "@/lib/format";
import { StatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/AsyncState";
export default function ChargersPage(){const {data,loading,error}=useOperatorData();if(loading)return <LoadingBlock/>;return <><header className="page-header"><div><span className="overline">INFRASTRUCTURE</span><h1>Bộ sạc sẵn sàng</h1><p>Backend hiện cung cấp danh sách charger available cho người dùng đã xác thực.</p></div></header>{error&&<div className="alert alert-error">{error.message}</div>}<div className="vehicle-grid">{data.chargers.map(c=><article className="card vehicle-card" key={c.id}><div className="vehicle-art">↯</div><div className="card-header"><div><h3>{c.name||c.code}</h3><p>{c.code}</p></div><StatusBadge status={c.status}/></div><div className="spec-row"><span>CÔNG SUẤT <strong>{formatNumber(c.max_power_kw," kW")}</strong></span><span>CHUẨN <strong>{c.connector_type}</strong></span></div></article>)}</div>{!data.chargers.length&&<div className="card empty-state">Không có charger sẵn sàng.</div>}</>}

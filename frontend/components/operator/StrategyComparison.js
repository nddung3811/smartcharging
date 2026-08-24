"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api/domain";
import { formatDateTime, formatNumber } from "@/lib/format";

export function StrategyComparison({ schedules }) {
  const requestIds = useMemo(
    () => [...new Set((schedules || []).map((item) => item.request_id).filter(Boolean))],
    [schedules],
  );
  const [requestId, setRequestId] = useState(requestIds[0] || "");
  const [comparison, setComparison] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!requestIds.includes(requestId)) setRequestId(requestIds[0] || "");
  }, [requestId, requestIds]);

  async function loadComparison() {
    if (!requestId) return;
    setLoading(true);
    setError("");
    try {
      setComparison(await api.verifiedStrategyComparison(requestId));
    } catch (requestError) {
      setComparison(null);
      setError(requestError.message || "Chưa có evidence chiến lược cho yêu cầu này.");
    } finally {
      setLoading(false);
    }
  }

  return <section className="card strategy-comparison"><div className="card-header"><div><span className="overline">COUNTERFACTUAL EVIDENCE</span><h2>So sánh chiến lược điều phối</h2></div><div className="strategy-controls"><select aria-label="Yêu cầu sạc cần so sánh" value={requestId} onChange={(event) => { setRequestId(event.target.value); setComparison(null); }}>{requestIds.map((id) => <option value={id} key={id}>Request {id.slice(0, 8)}</option>)}</select><button type="button" className="button button-secondary" disabled={!requestId || loading} onClick={loadComparison}>{loading ? "Đang đọc evidence…" : "So sánh"}</button></div></div>{!requestIds.length && <div className="empty-state">Chưa có yêu cầu trong các lịch điều phối để so sánh.</div>}{error && <div className="alert alert-error">{error}</div>}{comparison && <><div className={`strategy-snapshot ${comparison.current ? "current" : "historical"}`}><strong>{comparison.current ? "Snapshot hiện hành" : "Evidence lịch sử"}</strong><span>{comparison.same_snapshot ? "Mọi chiến lược dùng cùng snapshot" : "Không thể so sánh trực tiếp"}</span></div><div className="strategy-grid">{comparison.strategies.map((item) => <article key={item.strategy}><span>{item.label}</span><h3>{item.station_name}</h3><p>{item.rationale}</p><dl><div><dt>Di chuyển</dt><dd>{item.travel_minutes} phút</dd></div><div><dt>Hoàn thành</dt><dd>{formatDateTime(item.completion_at)}</dd></div><div><dt>Chi phí</dt><dd>{formatNumber(item.user_energy_fee, " đ")}</dd></div></dl></article>)}</div><details className="strategy-limitations"><summary>Phạm vi và giới hạn</summary><ul>{comparison.limitations.map((item) => <li key={item}>{item}</li>)}</ul><code>{comparison.snapshot_version}</code></details></>}</section>;
}

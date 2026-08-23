"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Shell, Section } from "../../../components/Shell";
import { eventMessage } from "../../../lib/copy";
import { productApi } from "../../../lib/api";

export default function EventsPage() {
  const [data, setData] = useState(null);
  const [filter, setFilter] = useState("ALL");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [stale, setStale] = useState(false);
  const dataRef = useRef(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const next = await productApi("/api/product/snapshot");
      dataRef.current = next;
      setData(next);
      setStale(false);
    } catch (loadError) {
      setStale(Boolean(dataRef.current));
      setError(loadError instanceof Error ? loadError.message : "Không thể tải event stream.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);
  const events = (data?.events || []).filter((event) => filter === "ALL" || event.source === filter);
  return (
    <Shell role="operator" onRefresh={load} refreshDisabled={loading}>
      <div className="page-heading">
        <div><span className="eyebrow">SỰ KIỆN</span><h1>Dòng thời gian sự kiện đáng tin cậy</h1><p>Bằng chứng dễ đọc, giữ nguyên nguồn có thẩm quyền của từng sự kiện.</p></div>
        <label className="visually-hidden" htmlFor="event-authority-filter">Lọc sự kiện theo authority</label>
        <select id="event-authority-filter" value={filter} onChange={(event) => setFilter(event.target.value)}>
          <option value="ALL">Tất cả</option><option value="RUNTIME">RUNTIME</option><option value="VERIFIER">VERIFIER</option><option value="WORKFLOW">WORKFLOW</option><option value="AGENT">AGENT</option>
        </select>
      </div>
      {error && <div className="panel error" role="alert">{error} {stale ? "Event bên dưới có thể đã cũ." : "Không có snapshot để hiển thị."} <button type="button" className="inline-retry" onClick={load} disabled={loading}>Thử tải lại</button></div>}
      <Section title="Luồng sự kiện">
        <div className="panel timeline" aria-live="polite">{!data && loading ? <div className="muted" role="status">Đang tải event stream…</div> : events.length ? events.map((event) => <div className="timeline-row" key={event.id}><time>{event.minute} phút</time><span className="source">{event.source}</span><span>{eventMessage(event)}</span></div>) : <div className="muted">Chưa có sự kiện phù hợp với bộ lọc.</div>}</div>
      </Section>
    </Shell>
  );
}

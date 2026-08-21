"use client";

import { useEffect, useState } from "react";
import { Shell, Section } from "../../../components/Shell";
import { eventMessage } from "../../../lib/copy";
import { productApi } from "../../../lib/api";

export default function EventsPage() {
  const [data, setData] = useState(null);
  const [filter, setFilter] = useState("ALL");
  useEffect(() => { productApi("/api/product/snapshot").then(setData); }, []);
  const events = (data?.events || []).filter((event) => filter === "ALL" || event.source === filter);
  return (
    <Shell role="operator">
      <div className="page-heading">
        <div><span className="eyebrow">SỰ KIỆN</span><h1>Dòng thời gian sự kiện đáng tin cậy</h1><p>Bằng chứng dễ đọc, giữ nguyên nguồn có thẩm quyền của từng sự kiện.</p></div>
        <select value={filter} onChange={(event) => setFilter(event.target.value)}>
          <option value="ALL">Tất cả</option><option value="RUNTIME">RUNTIME</option><option value="VERIFIER">VERIFIER</option><option value="WORKFLOW">WORKFLOW</option><option value="AGENT">AGENT</option>
        </select>
      </div>
      <Section title="Luồng sự kiện">
        <div className="panel timeline">{events.length ? events.map((event) => <div className="timeline-row" key={event.id}><time>{event.minute} phút</time><span className="source">{event.source}</span><span>{eventMessage(event)}</span></div>) : <div className="muted">Chưa có sự kiện phù hợp với bộ lọc.</div>}</div>
      </Section>
    </Shell>
  );
}

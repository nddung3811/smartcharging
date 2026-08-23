"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Shell, Section } from "../../../components/Shell";
import { productApi } from "../../../lib/api";

const SOURCE_LABELS = {
  DRIVER: "Tài xế",
  PRODUCT: "Hệ thống",
  OPTIMIZER: "Bộ tối ưu",
  OPERATOR: "Vận hành",
  SCHEDULER: "Lịch tự động",
  RUNTIME: "Trạng thái trạm",
  AGENT: "Trợ lý",
};

const EVENT_LABELS = {
  REQUEST_SUBMITTED: "Đã tiếp nhận yêu cầu sạc",
  OPTIMIZATION_QUEUED: "Đã đưa yêu cầu vào hàng chờ tối ưu",
  LOCATION_UPDATED: "Đã cập nhật vị trí và nhu cầu sạc",
  OPTIMIZATION_COMPLETED: "Đã hoàn tất tính toán phương án",
  DRIVER_SELECTION_SUBMITTED: "Tài xế đã chọn phương án",
  SELECTION_REVALIDATED: "Lựa chọn đã được kiểm tra lại",
  SELECTION_REQUIRES_REVIEW: "Lựa chọn cần người vận hành xem lại",
  ROLLING_TICK: "Hệ thống đã kiểm tra lại theo thời gian",
  CHARGER_FAULT: "Đã ghi nhận lỗi bộ sạc",
  RUNTIME_STATE_CHANGED: "Trạng thái vận hành đã thay đổi",
  CONVERSATION_TURN_RECORDED: "Trợ lý đã ghi nhớ lượt hội thoại",
  OPERATOR_ASSISTANT_TURN_RECORDED: "Trợ lý đã trả lời người vận hành",
};

function eventLabel(event) {
  return EVENT_LABELS[event.event_type] || "Đã ghi nhận thay đổi trạng thái";
}

function formatDateTime(value) {
  const date = new Date(value || "");
  if (Number.isNaN(date.getTime())) return "Chưa có thời gian";
  return new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit", year: "numeric" }).format(date);
}

export default function EventsPage() {
  const [events, setEvents] = useState([]);
  const [filter, setFilter] = useState("ALL");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [stale, setStale] = useState(false);

  const load = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    try {
      const payload = await productApi("/api/product/v2/operator/events");
      setEvents(Array.isArray(payload?.events) ? payload.events : []);
      setError("");
      setStale(false);
    } catch (loadError) {
      if (silent) setStale(true);
      else setError(loadError instanceof Error ? loadError.message : "Không thể tải luồng hoạt động.");
    } finally { if (!silent) setLoading(false); }
  }, []);

  useEffect(() => {
    load();
    const timer = globalThis.setInterval(() => load({ silent: true }), 2_000);
    return () => globalThis.clearInterval(timer);
  }, [load]);

  const sources = useMemo(() => [...new Set(events.map((event) => event.source))], [events]);
  const visible = [...events].reverse().filter((event) => filter === "ALL" || event.source === filter);

  return (
    <Shell role="operator" onRefresh={() => load()} refreshDisabled={loading}>
      <div className="page-heading">
        <div><span className="eyebrow">HOẠT ĐỘNG ĐÃ LƯU</span><h1>Diễn biến vận hành theo thời gian</h1><p>Mỗi dòng là một thay đổi nghiệp vụ thật. Mã và dữ liệu kỹ thuật được thu gọn để người vận hành chỉ mở khi cần truy vết.</p></div>
        <label className="field" htmlFor="event-source-filter"><span>Nguồn ghi nhận</span><select id="event-source-filter" value={filter} onChange={(event) => setFilter(event.target.value)}><option value="ALL">Tất cả nguồn</option>{sources.map((source) => <option value={source} key={source}>{SOURCE_LABELS[source] || "Nguồn hệ thống"}</option>)}</select></label>
      </div>
      {error && <div className="panel error" role="alert">{error} <button type="button" className="inline-retry" onClick={() => load()}>Thử lại</button></div>}
      {stale && !error && <div className="panel muted" role="status">Kết nối cập nhật vừa bị gián đoạn; đang hiển thị dữ liệu gần nhất. <button type="button" className="inline-retry" onClick={() => load()}>Kết nối lại</button></div>}
      <Section eyebrow="DÒNG HOẠT ĐỘNG" title={`${visible.length} sự kiện`}>
        <div className="panel timeline" aria-live="polite">
          {loading && !events.length ? <div className="muted" role="status">Đang tải hoạt động…</div> : visible.length ? visible.map((event) => (
            <div className="timeline-row" key={event.event_id}>
              <time>{formatDateTime(event.occurred_at)}</time>
              <span className="source">{SOURCE_LABELS[event.source] || "Hệ thống"}</span>
              <span><strong>{eventLabel(event)}</strong>{event.request_id && <><br /><Link href={`/operator/requests/${event.request_id}`}>Yêu cầu #{event.request_id.slice(0, 8).toUpperCase()}</Link></>}<details><summary>Xem chi tiết kỹ thuật</summary><code>{event.event_type} · {event.event_id}</code></details></span>
            </div>
          )) : <div className="muted">Chưa có sự kiện phù hợp với bộ lọc.</div>}
        </div>
      </Section>
    </Shell>
  );
}

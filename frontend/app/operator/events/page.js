"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Shell, Section } from "../../../components/Shell";
import { authorityLabel, eventMessage } from "../../../lib/copy";
import { productApi } from "../../../lib/api";
import { formatDatedMinute } from "../../../lib/time-view-model.mjs";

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
      setError(loadError instanceof Error ? loadError.message : "Không thể tải luồng sự kiện.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);
  const events = (data?.events || []).filter((event) => filter === "ALL" || event.source === filter);
  return (
    <Shell role="operator" onRefresh={load} refreshDisabled={loading}>
      <div className="page-heading">
        <div><span className="eyebrow">NHẬT KÝ HỆ THỐNG</span><h1>Thay đổi và quyết định đã ghi nhận</h1><p>Dùng để truy vết điều gì đã xảy ra, vào lúc nào và nguồn nào xác nhận. Trang này chỉ để xem, không trực tiếp điều khiển trạm.</p></div>
        <label className="visually-hidden" htmlFor="event-authority-filter">Lọc sự kiện theo nguồn</label>
        <select id="event-authority-filter" value={filter} onChange={(event) => setFilter(event.target.value)}>
          <option value="ALL">Tất cả</option><option value="RUNTIME">Vận hành</option><option value="VERIFIER">Kiểm chứng</option><option value="WORKFLOW">Quy trình</option><option value="AGENT">Trợ lý</option>
        </select>
      </div>
      {error && <div className="panel error" role="alert">{error} {stale ? "Sự kiện bên dưới có thể đã cũ." : "Không có dữ liệu để hiển thị."} <button type="button" className="inline-retry" onClick={load} disabled={loading}>Thử tải lại</button></div>}
      <div className="panel muted">Sự kiện vận hành như lỗi hoặc khôi phục bộ sạc có thể làm hệ thống tính lại trạng thái và phương án. Sự kiện kiểm chứng, quy trình và trợ lý là dấu vết quyết định để đối chiếu; bản thân danh sách này không tạo hành động mới.</div>
      <Section title="Nhật ký theo thời gian">
        <div className="panel timeline" aria-live="polite">{!data && loading ? <div className="muted" role="status">Đang tải luồng sự kiện…</div> : events.length ? events.map((event) => <div className="timeline-row" key={event.id}><time>{formatDatedMinute(event.minute, data?.clock?.anchor_date || data?.clock?.date)}</time><span className="source">{authorityLabel(event.source)}</span><span>{eventMessage(event)}</span></div>) : <div className="muted">Chưa có sự kiện phù hợp với bộ lọc.</div>}</div>
      </Section>
    </Shell>
  );
}

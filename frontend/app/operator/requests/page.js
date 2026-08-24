"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Shell } from "../../../components/Shell";
import { productApi } from "../../../lib/api";
import {
  filterOperatorQueue,
  operatorKpis,
  operatorStatusLabel,
  policyRows,
  sortOperatorQueue,
} from "../../../lib/operator-dashboard-view-model.mjs";
import styles from "../../../components/operator/LiveOperatorWorkspace.module.css";

const FILTERS = [["ALL", "Tất cả"], ["ATTENTION", "Cần xử lý"], ["PROCESSING", "Đang chạy"], ["READY", "Có phương án"]];
const SOURCE_LABELS = { DRIVER: "Tài xế", PRODUCT: "Hệ thống", OPTIMIZER: "Bộ tối ưu", OPERATOR: "Vận hành", SCHEDULER: "Lịch tự động", AGENT: "Trợ lý" };
const EVENT_LABELS = {
  REQUEST_SUBMITTED: "Đã tiếp nhận yêu cầu sạc",
  OPTIMIZATION_QUEUED: "Đã đưa yêu cầu vào hàng chờ tối ưu",
  LOCATION_UPDATED: "Đã cập nhật vị trí và nhu cầu sạc",
  OPTIMIZATION_COMPLETED: "Đã hoàn tất tính toán phương án",
  DRIVER_SELECTION_SUBMITTED: "Tài xế đã chọn một phương án",
  SELECTION_REVALIDATED: "Lựa chọn đã được kiểm tra lại",
  SELECTION_REQUIRES_REVIEW: "Lựa chọn cần người vận hành xem lại",
  CONVERSATION_TURN_RECORDED: "Trợ lý đã ghi nhớ lượt hội thoại",
  OPERATOR_ASSISTANT_TURN_RECORDED: "Trợ lý đã trả lời người vận hành",
  RESERVATION_CREATED: "Tài xế đã giữ chỗ",
  RESERVATION_CHECKED_IN: "Tài xế đã đến trạm",
  RESERVATION_CANCELLED: "Tài xế đã hủy giữ chỗ",
  RESERVATION_NO_SHOW: "Đã giải phóng chỗ do quá hạn",
  CHARGING_SESSION_CREATED: "Đã tạo phiên sạc",
  CHARGING_CONNECTED: "Xe đã kết nối bộ sạc",
  CHARGING_CHARGING: "Phiên sạc đang hoạt động",
  CHARGING_COMPLETED: "Phiên sạc đã hoàn tất",
  CHARGING_PAUSED: "Phiên sạc tạm dừng",
  CHARGING_FAULTED: "Phiên sạc cần xử lý",
};

function formatDateTime(value) {
  const date = new Date(value || "");
  if (Number.isNaN(date.getTime())) return "Chưa có";
  return new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit", year: "numeric" }).format(date);
}

function formatTime(value) {
  const date = new Date(value || "");
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit" }).format(date);
}

function formatNumber(value, maximumFractionDigits = 1) {
  const number = Number(value);
  return Number.isFinite(number) ? new Intl.NumberFormat("vi-VN", { maximumFractionDigits }).format(number) : "Chưa có";
}

function formatMoney(value) {
  const number = Number(value);
  return Number.isFinite(number) ? `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 }).format(Math.round(number))} đ` : "Chưa đánh giá";
}

function formatDuration(value) {
  const milliseconds = Number(value);
  if (!Number.isFinite(milliseconds)) return "Chưa có";
  return milliseconds < 1000 ? `${Math.round(milliseconds)} ms` : `${formatNumber(milliseconds / 1000)} giây`;
}

function formatMinuteOfDay(value) {
  const minute = Number(value);
  if (!Number.isFinite(minute)) return "Chưa có";
  return `${String(Math.floor(minute / 60) % 24).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
}

function shortId(value) { return value ? value.slice(0, 8).toUpperCase() : "—"; }

function StatusPill({ value }) {
  return <span className={styles.statusPill} data-status={value}>{operatorStatusLabel(value)}</span>;
}

function KpiCard({ label, value, note, tone = "default" }) {
  return <article className={styles.kpiCard} data-tone={tone}><span>{label}</span><strong>{value}</strong><small>{note}</small></article>;
}

function QueueItem({ request, selected, onSelect }) {
  return (
    <button type="button" className={styles.queueItem} data-selected={selected || undefined} onClick={() => onSelect(request.request_id)}>
      <div className={styles.queueItemTop}><strong>#{shortId(request.request_id)}</strong><time>{formatTime(request.updated_at)}</time></div>
      <p>{request.utterance}</p>
      <div className={styles.queueItemMeta}><StatusPill value={request.status} /><span>{request.offer_count ? `${request.offer_count} phương án` : request.connector_type || "Chưa đủ dữ liệu"}</span></div>
    </button>
  );
}

function OfferRow({ offer, selectedStationId }) {
  return (
    <article className={styles.offerRow} data-selected={offer.station_id === selectedStationId || undefined}>
      <div>
        <span>{offer.recommendation_label || "Phương án đã xác minh"}</span>
        <Link href={`/operator/stations/${offer.station_id}`}>{offer.station?.name || offer.station_id}</Link>
        <small>{offer.station?.address || "Chưa có địa chỉ chi tiết"}</small>
        <small>{offer.charger_id || "Bộ sạc chưa xác định"} · {formatNumber(offer.charger_power_kw, 0)} kW</small>
      </div>
      <dl>
        <div><dt>Di chuyển</dt><dd>{formatNumber(offer.travel_time_min ?? offer.travel_minutes, 0)} phút</dd></div>
        <div><dt>Hoàn tất</dt><dd>{formatMinuteOfDay(offer.completion_minute)}</dd></div>
        <div><dt>Chi phí</dt><dd>{formatMoney(offer.economic?.estimated_procurement_cost)}</dd></div>
      </dl>
    </article>
  );
}

function ActivityFeed({ events }) {
  return (
    <section className={styles.activityCard} aria-labelledby="operator-activity-title">
      <header><div><span>HOẠT ĐỘNG NGHIỆP VỤ</span><h2 id="operator-activity-title">Diễn biến yêu cầu</h2></div><strong>{events.length} sự kiện</strong></header>
      {events.length ? <ol>{[...events].reverse().slice(0, 7).map((event) => <li key={event.event_id}><time>{formatTime(event.occurred_at)}</time><div><strong>{EVENT_LABELS[event.event_type] || "Trạng thái đã thay đổi"}</strong><small>{SOURCE_LABELS[event.source] || "Hệ thống"}</small></div></li>)}</ol> : <p className={styles.emptyState}>Chưa có hoạt động được ghi nhận cho yêu cầu này.</p>}
      <details className={styles.technicalDisclosure}><summary>Xem chi tiết kỹ thuật</summary><div>{events.map((event) => <code key={event.event_id}>{event.event_type} · {event.event_id}</code>)}</div></details>
    </section>
  );
}

function RuntimeCard({ projection, busy, onAction }) {
  const reservation = projection?.reservation;
  const charging = projection?.charging_session;
  if (!reservation && !charging) return null;
  const reservationLabels = {
    RESERVED: "Đang giữ chỗ", CHECKED_IN: "Đã đến trạm", CONSUMED: "Đã chuyển sang phiên sạc",
    CANCELLED: "Đã hủy", NO_SHOW: "Quá hạn có mặt", INVALIDATED: "Không còn hiệu lực",
  };
  const chargingLabels = {
    WAITING_FOR_CONNECTION: "Chờ kết nối", CONNECTED: "Đã kết nối", CHARGING: "Đang sạc",
    PAUSED: "Tạm dừng", COMPLETED: "Đã hoàn tất", FAULTED: "Cần xử lý", CANCELLED: "Đã hủy",
  };
  return (
    <section className={styles.runtimeCard} aria-labelledby="operator-runtime-title">
      <header><div><span>TRẠNG THÁI THỰC TẾ</span><h2 id="operator-runtime-title">Giữ chỗ và phiên sạc</h2></div><small>{charging?.source_kind === "SIMULATION" ? "Mô phỏng có lưu dữ liệu" : "Dữ liệu vận hành"}</small></header>
      <div className={styles.runtimeGrid}>
        {reservation && <article><span>GIỮ CHỖ</span><strong>{reservationLabels[reservation.status] || "Đang cập nhật"}</strong><dl><div><dt>Trạm</dt><dd>{reservation.station_id}</dd></div><div><dt>Dự kiến đến</dt><dd>{formatDateTime(reservation.arrival_due_at)}</dd></div><div><dt>Giữ đến</dt><dd>{formatDateTime(reservation.hold_until)}</dd></div></dl></article>}
        {charging && <article><span>PHIÊN SẠC</span><strong>{chargingLabels[charging.status] || "Đang cập nhật"}</strong><dl><div><dt>Đã nạp</dt><dd>{formatNumber(charging.delivered_energy_kwh)} kWh</dd></div><div><dt>Công suất</dt><dd>{formatNumber(charging.current_power_kw)} kW</dd></div><div><dt>Dự kiến xong</dt><dd>{formatDateTime(charging.estimated_completion_at)}</dd></div></dl></article>}
      </div>
      {reservation && ["RESERVED", "CHECKED_IN"].includes(reservation.status) && <div className={styles.runtimeActions}><button type="button" disabled={busy} onClick={() => onAction("EXTEND")}>Gia hạn 10 phút</button><button type="button" disabled={busy} onClick={() => onAction("RELEASE")}>Giải phóng và tối ưu lại</button></div>}
      <details className={styles.technicalDisclosure}><summary>Nguồn và phiên bản kỹ thuật</summary><div><code>{charging?.source_kind || "PERSISTED_RESERVATION"}</code><code>reservation v{reservation?.version || "—"} · charging v{charging?.version || "—"}</code></div></details>
    </section>
  );
}

function PolicyComparison({ projection }) {
  const rows = policyRows(projection);
  const offers = projection?.offers || [];
  const policyStationName = (stationId) => offers.find((offer) => offer.station_id === stationId)?.station?.name || stationId || "—";
  const baseline = rows.find((row) => row.policy_id === "P036" && row.available)?.metrics;
  return (
    <section className={styles.policyCard} aria-labelledby="policy-comparison-title">
      <header><div><span>SO SÁNH CÙNG DỮ LIỆU ĐẦU VÀO</span><h2 id="policy-comparison-title">Hiệu quả các cách điều phối</h2></div><small>{rows.length ? `${rows.length} chính sách` : "Chưa đánh giá"}</small></header>
      {rows.length ? <div className={styles.policyRows}>{rows.map((row) => <article key={row.policy_id} data-primary={row.policy_id === "P036" || undefined}>
        <div><strong>{row.label}</strong><small>{row.available ? "Đã đánh giá" : "Chưa đủ dữ liệu tải trạm"}</small></div>
        {row.available ? <><dl><div><dt>Trạm</dt><dd>{policyStationName(row.metrics.selected_station_id)}</dd></div><div><dt>Di chuyển</dt><dd>{formatNumber(row.metrics.travel_time_min, 0)} phút</dd></div><div><dt>Chi phí</dt><dd>{formatMoney(row.metrics.estimated_cost_vnd)}</dd></div></dl><span className={styles.policyDelta}>{row.policy_id === "P036" ? "Mốc so sánh" : baseline ? `Chênh ${formatNumber(Number(row.metrics.travel_time_min) - Number(baseline.travel_time_min), 0)} phút · ${formatMoney(Number(row.metrics.estimated_cost_vnd) - Number(baseline.estimated_cost_vnd))}` : "Chưa có mốc P-036"}</span></> : <span className={styles.unavailablePolicy}>Không suy diễn khi thiếu dữ liệu tải tức thời</span>}
      </article>)}</div> : <p className={styles.emptyState}>Lần chạy này chưa lưu so sánh chính sách trên cùng bản dữ liệu. Hệ thống không dựng số liệu minh họa để lấp chỗ trống.</p>}
    </section>
  );
}

function ContextAssistant({ request, onRequestUpdate }) {
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const requestIdRef = useRef(request?.request_id);
  const history = request?.projection?.operator_conversation || [];
  useEffect(() => {
    requestIdRef.current = request?.request_id;
    setInput("");
    setError("");
    setBusy(false);
  }, [request?.request_id]);
  const ask = async (utterance) => {
    const text = String(utterance || "").trim();
    if (!text || busy) return;
    setBusy(true);
    setError("");
    const requestId = request.request_id;
    try {
      const payload = await productApi(`/api/product/v2/operator/requests/${requestId}/assistant`, { method: "POST", body: JSON.stringify({ utterance: text }) });
      if (requestIdRef.current !== requestId) return;
      setInput("");
      onRequestUpdate(payload.request);
    } catch (requestError) {
      if (requestIdRef.current !== requestId) return;
      setError(requestError instanceof Error ? requestError.message : "Trợ lý chưa thể trả lời.");
    } finally { if (requestIdRef.current === requestId) setBusy(false); }
  };
  return (
    <details className={styles.contextAssistant}>
      <summary>Trợ lý vận hành theo yêu cầu đang chọn</summary>
      <p>Hội thoại được lưu theo yêu cầu. Trợ lý chỉ đọc và diễn giải dữ liệu đã lưu, không thay quyết định của bộ tối ưu.</p>
      <div className={styles.assistantSuggestions}><button type="button" onClick={() => ask("Tóm tắt nhu cầu và trạng thái hiện tại")}>Tóm tắt hiện tại</button><button type="button" onClick={() => ask("Tại sao phương án đầu phù hợp?")}>Giải thích phương án đầu</button><button type="button" onClick={() => ask("Có rủi ro nào cần xử lý?")}>Kiểm tra rủi ro</button></div>
      {history.length > 0 && <div className={styles.assistantHistory}>{history.map((message, index) => <article key={`${message.role}-${index}`} data-role={message.role}><strong>{message.role === "assistant" ? "Trợ lý" : "Bạn"}</strong><span>{message.content}</span></article>)}</div>}
      <form className={styles.assistantComposer} onSubmit={(event) => { event.preventDefault(); ask(input); }}><label><span className="visually-hidden">Hỏi trợ lý vận hành</span><input value={input} onChange={(event) => setInput(event.target.value)} placeholder="Hỏi tiếp về yêu cầu, phương án hoặc sự kiện…" /></label><button disabled={busy || !input.trim()}>{busy ? "Đang trả lời…" : "Gửi"}</button></form>
      {error && <p className={styles.assistantError} role="alert">{error}</p>}
    </details>
  );
}

export default function OperatorRequestsPage() {
  const [requests, setRequests] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [selected, setSelected] = useState(null);
  const [events, setEvents] = useState([]);
  const [filter, setFilter] = useState("ALL");
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");
  const [stale, setStale] = useState(false);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [runtimeBusy, setRuntimeBusy] = useState(false);

  const loadQueue = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    try {
      const payload = await productApi("/api/product/v2/operator/requests?compact=true&limit=100");
      const next = Array.isArray(payload?.requests) ? payload.requests : [];
      setRequests(next);
      setSelectedId((current) => current && next.some((item) => item.request_id === current) ? current : sortOperatorQueue(next)[0]?.request_id || null);
      setLastUpdated(new Date());
      setError("");
      setStale(false);
    } catch (loadError) {
      if (silent) setStale(true);
      else setError(loadError instanceof Error ? loadError.message : "Không thể tải hàng chờ điều phối.");
    } finally { if (!silent) setLoading(false); }
  }, []);

  const loadDetail = useCallback(async (requestId, { silent = false } = {}) => {
    if (!requestId) return;
    if (!silent) {
      setDetailLoading(true);
      setSelected(null);
      setEvents([]);
    }
    try {
      const [request, eventPayload] = await Promise.all([
        productApi(`/api/product/v2/operator/requests/${requestId}`),
        productApi(`/api/product/v2/operator/events?request_id=${encodeURIComponent(requestId)}`),
      ]);
      setSelected(request);
      setEvents(eventPayload?.events || []);
      setStale(false);
    } catch (loadError) {
      if (silent) setStale(true);
      else setError(loadError instanceof Error ? loadError.message : "Không thể tải chi tiết yêu cầu.");
    } finally {
      if (!silent) setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    loadQueue();
    const timer = globalThis.setInterval(() => loadQueue({ silent: true }), 2_000);
    return () => globalThis.clearInterval(timer);
  }, [loadQueue]);

  useEffect(() => {
    if (!selectedId) return undefined;
    loadDetail(selectedId);
    const timer = globalThis.setInterval(() => loadDetail(selectedId, { silent: true }), 2_000);
    return () => globalThis.clearInterval(timer);
  }, [loadDetail, selectedId]);

  const kpis = operatorKpis(requests);
  const filtered = useMemo(() => filterOperatorQueue(requests, filter, query), [filter, query, requests]);
  const projection = selected?.projection || {};
  const canonical = projection.canonical_request || {};
  const offers = projection.offers || [];
  const optimization = projection.optimization || {};
  const selectedStationId = projection.selection_intent?.station_id;
  const selectedStationName = offers.find((offer) => offer.station_id === selectedStationId)?.station?.name;

  const interveneReservation = async (action) => {
    const reservation = projection.reservation;
    if (!reservation || runtimeBusy) return;
    const reason = globalThis.prompt(
      action === "EXTEND" ? "Lý do gia hạn giữ chỗ:" : "Lý do giải phóng giữ chỗ:",
      action === "EXTEND" ? "Tài xế đã xác nhận đang đến" : "Điều phối lại theo trạng thái hiện tại",
    );
    if (!reason?.trim()) return;
    if (action === "RELEASE" && !globalThis.confirm("Giải phóng giữ chỗ và đưa yêu cầu vào luồng tối ưu lại?")) return;
    setRuntimeBusy(true);
    try {
      await productApi(`/api/product/v2/operator/reservations/${reservation.reservation_id}/commands`, {
        method: "POST",
        body: JSON.stringify({ action, expected_version: reservation.version, reason: reason.trim(), extension_minutes: 10 }),
      });
      await Promise.all([loadQueue({ silent: true }), loadDetail(selectedId, { silent: true })]);
    } catch (runtimeError) {
      setError(runtimeError instanceof Error ? runtimeError.message : "Không thể cập nhật giữ chỗ.");
    } finally { setRuntimeBusy(false); }
  };

  return (
    <Shell role="operator" onRefresh={() => { loadQueue(); loadDetail(selectedId); }} refreshDisabled={loading}>
      <div className={styles.operatorPage}>
        <header className={styles.pageHeading}><div><span>TRUNG TÂM ĐIỀU PHỐI TRỰC TUYẾN</span><h1>Hàng chờ và quyết định vận hành</h1><p>Theo dõi yêu cầu tài xế, kết quả tối ưu và thay đổi có ý nghĩa trên cùng một màn hình.</p></div><div className={styles.liveMeta}><i aria-hidden="true" /><span>Dữ liệu đã lưu</span><small>{lastUpdated ? `Cập nhật ${formatTime(lastUpdated)}` : "Đang kết nối"}</small></div></header>
        {error && <div className={styles.errorBanner} role="alert">{error}<button type="button" onClick={() => loadQueue()}>Thử lại</button></div>}
        {stale && !error && <div className={styles.staleBanner} role="status">Kết nối cập nhật vừa bị gián đoạn; màn hình đang giữ dữ liệu gần nhất.<button type="button" onClick={() => { loadQueue(); loadDetail(selectedId); }}>Kết nối lại</button></div>}
        <section className={styles.kpiGrid} aria-label="Tổng quan hàng chờ">
          <KpiCard label="Yêu cầu đang theo dõi" value={kpis.total} note="Nguồn: yêu cầu đã lưu" />
          <KpiCard label="Cần người vận hành" value={kpis.attention} note="Lỗi, không có nghiệm hoặc cần xem lại" tone={kpis.attention ? "danger" : "good"} />
          <KpiCard label="Đang tính toán" value={kpis.processing} note="Bộ xử lý đang tối ưu hoặc kiểm tra lại" tone="working" />
          <KpiCard label="Có phương án" value={kpis.ready} note="Đã có kết quả để tài xế xem xét" tone="good" />
        </section>
        <div className={styles.workspaceGrid}>
          <aside className={styles.queuePane} aria-labelledby="operator-queue-title">
            <header><div><span>HÀNG CHỜ</span><h2 id="operator-queue-title">Yêu cầu gần đây</h2></div><strong>{filtered.length}/{requests.length}</strong></header>
            <label className={styles.searchField}><span className="visually-hidden">Tìm yêu cầu</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Tìm mã hoặc nội dung…" /></label>
            <div className={styles.filterBar} role="group" aria-label="Lọc hàng chờ">{FILTERS.map(([value, label]) => <button type="button" key={value} data-active={filter === value || undefined} onClick={() => setFilter(value)}>{label}</button>)}</div>
            <div className={styles.queueList}>{loading && !requests.length ? <p className={styles.emptyState}>Đang tải hàng chờ…</p> : filtered.length ? filtered.map((request) => <QueueItem key={request.request_id} request={request} selected={request.request_id === selectedId} onSelect={setSelectedId} />) : <p className={styles.emptyState}>Không có yêu cầu phù hợp bộ lọc.</p>}</div>
          </aside>
          <main className={styles.detailPane}>
            {selected ? <>
              <section className={styles.requestHero}>
                <header><div><span>YÊU CẦU #{shortId(selected.request_id)}</span><h2>{selected.utterance}</h2></div><StatusPill value={selected.status} /></header>
                <dl className={styles.requestFacts}><div><dt>Năng lượng cần</dt><dd>{formatNumber(canonical.required_energy_kwh)} kWh</dd></div><div><dt>Đầu nối</dt><dd>{canonical.connector_type || "Chưa có"}</dd></div><div><dt>Hạn hoàn tất</dt><dd>{formatDateTime(canonical.energy_deadline_at)}</dd></div><div><dt>Lựa chọn tài xế</dt><dd>{selectedStationName || (selectedStationId ? "Trạm đã chọn" : "Chưa chọn")}</dd></div></dl>
                <div className={styles.optimizationStrip}><div><span>Lần tối ưu hiện tại</span><strong>{optimization.status === "COMPLETED" ? "Đã hoàn tất" : operatorStatusLabel(selected.status)}</strong></div><div><span>Thời gian xử lý</span><strong>{formatDuration(optimization.duration_ms)}</strong></div><div><span>Phương án xác minh</span><strong>{offers.length}</strong></div><details><summary>Xem chi tiết kỹ thuật</summary><code>{optimization.network_snapshot_version || "Chưa có phiên bản dữ liệu"}</code></details></div>
              </section>
              <RuntimeCard projection={projection} busy={runtimeBusy} onAction={interveneReservation} />
              <ContextAssistant request={selected} onRequestUpdate={setSelected} />
            </> : <section className={styles.requestHero}><p className={styles.emptyState}>{selectedId && detailLoading ? "Đang tải chi tiết yêu cầu…" : "Chọn một yêu cầu trong hàng chờ để xem chi tiết."}</p></section>}
          </main>
          <aside className={styles.contextPane}><ActivityFeed events={events} /></aside>
        </div>
        {selected && <PolicyComparison projection={projection} />}
      </div>
    </Shell>
  );
}

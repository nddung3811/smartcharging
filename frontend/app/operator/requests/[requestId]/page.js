"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Shell, Section, Status } from "../../../../components/Shell";
import { authorityLabel, eventMessage, statusLabel, unavailable } from "../../../../lib/copy";
import { productApi } from "../../../../lib/api";

function formatTravel(minutes) {
  return minutes === null || minutes === undefined ? unavailable : `${Number(minutes).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} phút`;
}

function formatDateTime(value) {
  const date = new Date(value || "");
  if (Number.isNaN(date.getTime())) return unavailable;
  return new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  }).format(date);
}

function formatNumber(value, unit = "") {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return unavailable;
  return `${Number(value).toLocaleString("vi-VN", { maximumFractionDigits: 1 })}${unit}`;
}

export default function RequestPage() {
  const { requestId } = useParams();
  const [request, setRequest] = useState(null);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [stale, setStale] = useState(false);
  const requestRef = useRef(null);

  const load = useCallback(async ({ silent = false } = {}) => {
    if (!silent) {
      setLoading(true);
      setError("");
    }
    try {
      const [persisted, persistedEvents] = await Promise.all([
        productApi(`/api/product/v2/operator/requests/${requestId}`),
        productApi(`/api/product/v2/operator/events?request_id=${encodeURIComponent(requestId)}`),
      ]);
      requestRef.current = persisted;
      setRequest(persisted);
      setEvents(persistedEvents.events || []);
      setError("");
      setStale(false);
    } catch (loadError) {
      if (requestRef.current) setStale(true);
      if (!silent) setError(loadError instanceof Error ? loadError.message : "Không thể tải yêu cầu hiện hành.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [requestId]);

  useEffect(() => {
    load();
    const timer = globalThis.setInterval(() => load({ silent: true }), 2_000);
    return () => globalThis.clearInterval(timer);
  }, [load]);

  const projection = request?.projection || {};
  const canonical = projection.canonical_request || {};
  const optimization = projection.optimization || {};
  const alternatives = projection.offers || [];
  const selectedStationId = projection.selection_intent?.station_id;
  const selectedOffer = alternatives.find((offer) => offer.station_id === selectedStationId);

  return (
    <Shell role="operator" onRefresh={() => load()} refreshDisabled={loading}>
      <div className="page-heading">
        <div>
          <span className="eyebrow">CHI TIẾT YÊU CẦU</span>
          <h1>Yêu cầu #{String(requestId).slice(0, 8).toUpperCase()}</h1>
          <p>Nhu cầu tài xế, kết quả tối ưu và hoạt động đã lưu của đúng yêu cầu này.</p>
        </div>
        {request && <Status value={request.status} />}
      </div>

      {error && <div className="panel error" role="alert">{error} {request ? "Dữ liệu bên dưới có thể đã cũ." : "Chưa có dữ liệu để hiển thị."} <button type="button" className="inline-retry" onClick={() => load()} disabled={loading}>Thử tải lại</button></div>}
      {stale && !error && <div className="panel muted" role="status">Kết nối cập nhật vừa bị gián đoạn; đang hiển thị dữ liệu gần nhất. <button type="button" className="inline-retry" onClick={() => load()}>Kết nối lại</button></div>}
      {!request && loading && <div className="panel muted" role="status">Đang tải yêu cầu hiện hành…</div>}
      {!request && !loading && !error && <div className="panel muted">Không tìm thấy dữ liệu cho yêu cầu này.</div>}

      {request && (
        <>
          <Section eyebrow="NHU CẦU CỦA TÀI XẾ" title={statusLabel(request.status)}>
            <div className="panel data-list">
              <div className="data-row">
                <div>
                  <strong>{request.utterance}</strong>
                  <details><summary>Xem chi tiết kỹ thuật</summary><code>{request.request_id} · phiên bản {request.version} · {request.status}</code></details>
                </div>
              </div>
            </div>
            <div className="grid">
              <div className="span-3 panel summary-item"><span className="eyebrow">NĂNG LƯỢNG CẦN</span><strong>{formatNumber(canonical.required_energy_kwh, " kWh")}</strong></div>
              <div className="span-3 panel summary-item"><span className="eyebrow">ĐẦU NỐI</span><strong>{canonical.connector_type || unavailable}</strong></div>
              <div className="span-3 panel summary-item"><span className="eyebrow">HẠN HOÀN TẤT</span><strong>{formatDateTime(canonical.energy_deadline_at)}</strong></div>
              <div className="span-3 panel summary-item"><span className="eyebrow">LỰA CHỌN TÀI XẾ</span><strong>{selectedOffer?.station?.name || selectedStationId || "Chưa chọn"}</strong></div>
            </div>
          </Section>

          <Section eyebrow="KẾT QUẢ TỐI ƯU ĐÃ LƯU" title={statusLabel(request.status)}>
            <div className="grid">
              <div className="span-4 panel summary-item">
                <span className="eyebrow">TRẠNG THÁI</span>
                <strong>{statusLabel(request.status)}</strong>
                <small>Tự cập nhật mỗi 2 giây; tải lại trang không làm mất kết quả.</small>
              </div>
              <div className="span-4 panel summary-item">
                <span className="eyebrow">PHIÊN BẢN DỮ LIỆU MẠNG</span>
                <strong>{optimization.network_snapshot_version ? "Đã khóa cho lần tối ưu" : unavailable}</strong>
                <small>Nguồn đầu vào cố định của lần tối ưu này.</small>
                {optimization.network_snapshot_version && <details><summary>Xem chi tiết kỹ thuật</summary><code>{optimization.network_snapshot_version}</code></details>}
              </div>
              <div className="span-4 panel summary-item">
                <span className="eyebrow">THỜI GIAN XỬ LÝ</span>
                <strong>{formatNumber(optimization.duration_ms, " ms")}</strong>
                <small>Đo tại bộ xử lý, không phải thời gian chờ hiển thị.</small>
              </div>
            </div>
          </Section>

          <Section eyebrow="PHƯƠNG ÁN HIỆN TẠI" title={`${alternatives.length} phương án`}>
            <div className="offer-list">
              {alternatives.length ? alternatives.map((offer) => (
                <div className="offer" key={offer.offer_id || offer.station_id}>
                  <div>
                    <Status value={offer.verification_status || offer.status} />
                    <h3>{offer.station?.name || offer.station_id}</h3>
                    <div className="offer-meta">
                      <span>{offer.station?.address || "Chưa có địa chỉ chi tiết"}</span>
                      <span>{formatTravel(offer.travel_time_min ?? offer.travel_minutes)}</span>
                      <span>{formatNumber(offer.charger_power_kw, " kW")}</span>
                    </div>
                  </div>
                </div>
              )) : <div className="panel muted">{request.status === "OPTIMIZING" ? "Bộ xử lý đang đánh giá trên phiên bản dữ liệu đã lưu." : "Chưa có phương án đã xác minh cho yêu cầu này."}</div>}
            </div>
          </Section>

          <Section eyebrow="HOẠT ĐỘNG NGHIỆP VỤ" title={`${events.length} sự kiện đã lưu`}>
            <div className="panel timeline">
              {[...events].reverse().slice(0, 12).map((event) => (
                <div className="timeline-row" key={event.event_id || event.id}>
                  <time>{formatDateTime(event.occurred_at)}</time>
                  <span className="source">{authorityLabel(event.source)}</span>
                  <span>{eventMessage({ ...event, type: event.event_type || event.type })}<details><summary>Xem chi tiết kỹ thuật</summary><code>{event.event_type || event.type} · {event.event_id || event.id}</code></details></span>
                </div>
              ))}
              {!events.length && <div className="muted">Chưa có hoạt động được ghi nhận cho yêu cầu này.</div>}
            </div>
          </Section>
        </>
      )}
    </Shell>
  );
}

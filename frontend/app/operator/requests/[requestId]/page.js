"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Shell, Section, Status } from "../../../../components/Shell";
import {
  authorityDescription,
  authorityLabel,
  driverAction,
  eventMessage,
  preferenceLabel,
  runtimePhaseLabel,
  serviceStatusLabel,
  stationName,
  statusLabel,
  unavailable,
  workflowLabel,
  workflowStatusLabel,
} from "../../../../lib/copy";
import { productApi } from "../../../../lib/api";
import { currentOperatorProposal } from "../../../../lib/operator-view-model.mjs";
import { formatClockMinute, formatDatedMinute } from "../../../../lib/time-view-model.mjs";

function formatMinute(minute) {
  return formatClockMinute(minute) || unavailable;
}

function formatTravel(minutes) {
  return minutes === null || minutes === undefined ? unavailable : minutes + " phút";
}

function operationalDetail(operational) {
  if (!operational) return "Chưa có ngữ cảnh vận hành hiện tại.";
  const charger = operational.charger_id || "Chưa có bộ sạc";
  const phase = runtimePhaseLabel(operational.phase);
  const serviceStatus = serviceStatusLabel(operational.service_status);
  return charger + " · " + phase + " · " + serviceStatus;
}

export default function RequestPage() {
  const { requestId } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [stale, setStale] = useState(false);
  const [durableRequest, setDurableRequest] = useState(null);
  const [durableEvents, setDurableEvents] = useState([]);
  const dataRef = useRef(null);

  const load = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    if (!silent) setError(null);
    try {
      const [next, persisted, persistedEvents] = await Promise.all([
        productApi("/api/product/snapshot"),
        productApi(`/api/product/v2/operator/requests/${requestId}`).catch(() => null),
        productApi(`/api/product/v2/operator/events?request_id=${encodeURIComponent(requestId)}`).catch(() => ({ events: [] })),
      ]);
      dataRef.current = next;
      setData(next);
      setDurableRequest(persisted);
      setDurableEvents(persistedEvents.events || []);
      setStale(false);
    } catch (loadError) {
      setStale(Boolean(dataRef.current));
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

  const legacyRequest = data?.requests?.find((item) => item.request_id === requestId);
  const request = legacyRequest || durableRequest;
  const durableOnly = Boolean(request && !legacyRequest);
  const operational = request?.current_operational_state;
  const alternatives = request?.current_verified_alternatives || durableRequest?.projection?.offers || [];
  const authority = request?.authority_summary || {};
  const action = request ? driverAction(request) : request?.driver_action;
  const proposal = currentOperatorProposal(request);
  const affectedWork = (data?.stations || []).flatMap((station) => (
    (station.affected_work || [])
      .filter((work) => work.request_id === requestId)
      .map((work) => ({ ...work, station_id: station.id, current_minute: station.current_minute }))
  ));
  const events = legacyRequest
    ? (data?.events || []).filter((event) => event.request_id === requestId)
    : durableEvents;

  return (
    <Shell role="operator" onRefresh={() => load()}>
      <div className="page-heading">
        <div>
          <span className="eyebrow">CHI TIẾT YÊU CẦU</span>
          <h1>Yêu cầu #{String(requestId).slice(0, 8).toUpperCase()}</h1>
          <p>Toàn cảnh vòng đời, phân biệt rõ nguồn vận hành, kiểm chứng, quy trình và trợ lý.</p>
        </div>
        {request && <Status value={request.status} />}
      </div>

      {error && <div className="panel error" role="alert">{error} {stale ? "Dữ liệu bên dưới có thể đã cũ." : "Không có snapshot để hiển thị."} <button type="button" className="inline-retry" onClick={load} disabled={loading}>Thử tải lại</button></div>}
      {!data && loading && <div className="panel muted" role="status">Đang tải yêu cầu hiện hành…</div>}

      {request ? (
        <>
          <Section eyebrow="NHU CẦU CỦA TÀI XẾ" title={durableOnly ? statusLabel(request.status) : "Yêu cầu đã tiếp nhận"}>
            <div className="panel data-list">
              <div className="data-row">
                <div>
                  <strong>{request.utterance}</strong>
                  <details><summary>Xem mã đối chiếu kỹ thuật</summary><code>{request.request_id}{request.version ? ` · phiên bản ${request.version}` : ""} · {request.status}</code></details>
                </div>
              </div>
            </div>
          </Section>
          {durableOnly && (
            <>
              <Section eyebrow="KẾT QUẢ TỐI ƯU ĐÃ LƯU" title={statusLabel(request.status)}>
                <div className="grid">
                  <div className="span-4 panel summary-item">
                    <span className="eyebrow">TRẠNG THÁI</span>
                    <strong>{statusLabel(request.status)}</strong>
                    <small>Tự cập nhật mỗi 2 giây; tải lại trang không làm mất kết quả.</small>
                  </div>
                  <div className="span-4 panel summary-item">
                    <span className="eyebrow">PHIÊN BẢN DỮ LIỆU MẠNG</span>
                    <strong>{request.projection?.optimization?.network_snapshot_version ? "Đã khóa cho lần tối ưu" : unavailable}</strong>
                    <small>Nguồn đầu vào cố định của lần tối ưu này.</small>
                    {request.projection?.optimization?.network_snapshot_version && <details><summary>Xem mã đối chiếu</summary><code>{request.projection.optimization.network_snapshot_version}</code></details>}
                  </div>
                  <div className="span-4 panel summary-item">
                    <span className="eyebrow">THỜI GIAN XỬ LÝ</span>
                    <strong>{request.projection?.optimization?.duration_ms ?? unavailable}{Number.isFinite(request.projection?.optimization?.duration_ms) ? " ms" : ""}</strong>
                    <small>Đo tại bộ xử lý, không phải thời gian chờ hiển thị.</small>
                  </div>
                </div>
              </Section>
              <Section eyebrow="PHƯƠNG ÁN HIỆN TẠI" title={`${alternatives.length} phương án`}>
                <div className="offer-list">
                  {alternatives.length ? alternatives.map((offer) => (
                    <div className="offer" key={offer.offer_id || offer.station_id}>
                      <div>
                        <Status value={offer.status} />
                        <h3>{offer.station?.name || offer.station_id}</h3>
                        <div className="offer-meta">
                          <span>{offer.station?.address || "Chưa có địa chỉ chi tiết"}</span>
                          <span>{formatTravel(offer.travel_time_min ?? offer.travel_minutes)}</span>
                          <span>{offer.charger_power_kw ? `${offer.charger_power_kw} kW` : "Chưa có dữ liệu công suất"}</span>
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
                      <time>{event.occurred_at ? new Date(event.occurred_at).toLocaleTimeString("vi-VN") : unavailable}</time>
                      <span className="source">{authorityLabel(event.source)}</span>
                      <span>{eventMessage({ ...event, type: event.event_type || event.type })}</span>
                    </div>
                  ))}
                </div>
              </Section>
            </>
          )}
          {!durableOnly && (
            <>
          <Section eyebrow="TÓM TẮT HIỆN TẠI" title="Nội dung cần chú ý lúc này">
            <div className="grid">
              <div className="span-4 panel summary-item">
                <span className="eyebrow">QUY TRÌNH HIỆN TẠI</span>
                <strong>{workflowLabel(request.current_workflow?.stage)}</strong>
                <small>Trạng thái quy trình đã được cập nhật theo dữ liệu hiện hành</small>
              </div>
              <div className="span-4 panel summary-item">
                <span className="eyebrow">TRẠNG THÁI VẬN HÀNH HIỆN TẠI</span>
                <strong>{operational ? stationName(operational.station_id) : unavailable}</strong>
                <small>{operationalDetail(operational)}</small>
              </div>
              <div className="span-4 panel summary-item">
                <span className="eyebrow">HÀNH ĐỘNG CỦA TÀI XẾ</span>
                <strong>{action?.label || unavailable}</strong>
                <small>{action?.detail || unavailable}</small>
              </div>
            </div>
          </Section>

          {affectedWork.length > 0 && (
            <Section eyebrow="VẬN HÀNH" title="Công việc bị ảnh hưởng hiện hành">
              <div className="panel data-list">
                {affectedWork.map((work) => (
                  <div className="data-row" key={`${work.station_id}-${work.charger_id}`}>
                    <div>
                      <strong>{stationName(work.station_id)} · {work.charger_id}</strong>
                      <small>{runtimePhaseLabel(work.phase)} · còn lại {work.remaining_energy_kwh} kWh · hạn {formatDatedMinute(work.energy_deadline_minute, data?.clock?.anchor_date || data?.clock?.date)} · cập nhật {formatDatedMinute(work.current_minute, data?.clock?.anchor_date || data?.clock?.date)}</small>
                    </div>
                    <Status value={work.service_status} />
                  </div>
                ))}
              </div>
            </Section>
          )}

          <Section eyebrow="QUY TRÌNH" title="Các bước quy trình hiện tại">
            <div className="panel workflow-steps">
              {(request.workflow_steps || []).map((step) => (
                <div className={"workflow-step workflow-" + step.status} key={step.stage}>
                  <span>{workflowStatusLabel(step.status)}</span>
                  <strong>{workflowLabel(step.stage)}</strong>
                </div>
              ))}
            </div>
          </Section>

          <Section eyebrow="KIỂM CHỨNG" title="Các phương án đã xác minh hiện tại">
            <div className="offer-list">
              {alternatives.length ? alternatives.map((offer) => (
                <div className="offer" key={offer.offer_id}>
                  <div>
                    <Status value={offer.status} />
                    <h3>{stationName(offer.station_id)}</h3>
                    <div className="offer-meta">
                      <span>{offer.charger_id || "Chưa có bộ sạc"} · {offer.connector || "Chưa có chuẩn đầu nối"}</span>
                      <span>Di chuyển {formatTravel(offer.travel_minutes)}</span>
                      <span>Đến dự kiến {formatMinute(offer.arrival_minute)}</span>
                      <span>Bắt đầu sạc {formatMinute(offer.charging_start_minute)}</span>
                      <span>Hoàn tất dự kiến {formatMinute(offer.completion_minute)}</span>
                    </div>
                    <div className="offer-note">
                      Trạng thái kiểm chứng: {statusLabel(offer.verification_status)} · {preferenceLabel(offer.preference)}.
                    </div>
                  </div>
                </div>
              )) : <div className="panel muted">Hiện chưa có phương án thay thế đã được xác minh.</div>}
            </div>
          </Section>

          <Section eyebrow="BỐN NGUỒN BẰNG CHỨNG" title="Nguồn của bằng chứng hiện tại">
            <div className="panel authority-list">
              {["RUNTIME", "VERIFIER", "WORKFLOW", "AGENT"].map((source) => {
                const item = authority[source] || {};
                const label = item.available
                  ? (source === "AGENT" ? "Đã có giải thích dựa trên bằng chứng hiện tại." : authorityDescription(source))
                  : source === "AGENT"
                    ? "Chưa ghi nhận giải thích của trợ lý cho yêu cầu này."
                    : authorityDescription(source);
                return (
                  <div className="data-row" key={source}>
                    <div>
                      <strong>{authorityLabel(source)}</strong>
                      <small>{label}</small>
                    </div>
                    <Status value={item.available ? "AVAILABLE" : "NOT_AVAILABLE"} />
                  </div>
                );
              })}
            </div>
          </Section>

          <Section eyebrow="DÒNG THỜI GIAN BẰNG CHỨNG" title="Các lớp bằng chứng đã ghi nhận">
            <div className="panel timeline">
              {events.length ? events.slice(0, 12).reverse().map((event) => (
                <div className="timeline-row" key={event.id}>
                  <time>{formatDatedMinute(event.minute, data?.clock?.anchor_date || data?.clock?.date)}</time>
                  <span className="source">{authorityLabel(event.source)}</span>
                  <span>{eventMessage(event)}</span>
                </div>
              )) : <div className="muted">Hiện chưa có sự kiện của yêu cầu.</div>}
            </div>
          </Section>

          {proposal && (
            <Section eyebrow="ĐỀ XUẤT KHÔNG RÀNG BUỘC" title="Đề xuất hành động">
              <div className="proposal">
                <strong>ĐỀ XUẤT HÀNH ĐỘNG ĐÃ SẴN SÀNG</strong>
                <p>
                  {stationName(proposal.station_id)} · {proposal.proposal_id}
                  <br />
                  Nguồn {proposal.source_version || unavailable}. Đây không phải là đặt chỗ, phiên sạc đã cam kết hay di chuyển phương tiện.
                </p>
              </div>
            </Section>
          )}
            </>
          )}
        </>
      ) : data && !loading ? <div className="panel muted">Không tìm thấy dữ liệu cho yêu cầu này.</div> : null}
    </Shell>
  );
}

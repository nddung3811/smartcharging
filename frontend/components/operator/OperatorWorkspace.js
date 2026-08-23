"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Shell, Status } from "../Shell";
import {
  authorityDescription,
  copilotAnswer,
  eventMessage,
  powerSourceLabel,
  requestDescription,
  stationName,
  workflowLabel,
  workflowStatusLabel,
} from "../../lib/copy";
import { productApi } from "../../lib/api";
import {
  attentionItems,
  copilotEvidenceRefs,
  currentNetworkMinute,
  fairnessEvidence,
  networkRows,
  operatorSuggestions,
  policyComparison,
  requestDetail,
  shouldAttachCopilotResponse,
  timelineEvents,
} from "../../lib/operator-view-model.mjs";
import styles from "./OperatorWorkspace.module.css";
import { formatClockMinute, formatDatedMinute } from "../../lib/time-view-model.mjs";
import { runtimePhaseLabel, serviceStatusLabel } from "../../lib/driver-view-model.mjs";

function present(value, suffix = "") {
  return value === null || value === undefined ? "Không có dữ liệu" : `${value}${suffix}`;
}

function formatVnd(value) {
  return value === null || value === undefined
    ? "Không có dữ liệu"
    : `${Math.round(value).toLocaleString("vi-VN")} đ`;
}

function sourceLabel(value) {
  return powerSourceLabel(value);
}

function AuthorityChip({ authority }) {
  return (
    <span className={styles.authorityChip} title={authorityDescription(authority)}>
      {({ RUNTIME: "Vận hành", VERIFIER: "Kiểm chứng", WORKFLOW: "Quy trình", AGENT: "Trợ lý", EVIDENCE: "Bằng chứng" })[authority] || "Nguồn hệ thống"}
    </span>
  );
}

function SurfaceHeading({ eyebrow, title, meta, id }) {
  return (
    <div className={styles.surfaceHeading}>
      <div>
        <span>{eyebrow}</span>
        <h2 id={id}>{title}</h2>
      </div>
      {meta && <small>{meta}</small>}
    </div>
  );
}

function SurfaceState({ children, kind = "empty", ...props }) {
  return <div className={`${styles.surfaceState} ${styles[kind] || ""}`} {...props}>{children}</div>;
}

function attentionDescription(item) {
  if (item.type === "CHARGER_FAULT") {
    return `${item.chargerId || "Bộ sạc"} chuyển sang trạng thái lỗi. ${item.requestId || "Yêu cầu liên quan"} có ${item.affectedCount} phiên bị gián đoạn cần xử lý.`;
  }
  if (item.type === "VERIFIED_ALTERNATIVE") {
    return `${item.requestId || "Yêu cầu liên quan"} có phương án thay thế đã được kiểm chứng; tài xế vẫn phải xác nhận lại.`;
  }
  if (item.type === "NO_VERIFIED_ALTERNATIVE") {
    return `${item.requestId || "Yêu cầu liên quan"} chưa có phương án thay thế đủ bằng chứng.`;
  }
  return item.message;
}

function NeedsAttention({ snapshot, loading, error, onSelect }) {
  const items = attentionItems(snapshot);
  return (
    <section className={`${styles.surface} ${styles.attentionSurface}`} aria-labelledby="attention-title" data-testid="needs-attention">
      <SurfaceHeading
        eyebrow="CẦN XỬ LÝ"
        title="Nội dung cần xử lý"
        id="attention-title"
        meta={loading ? "Đang đọc trạng thái hệ thống…" : `${items.length} mục hiện hành`}
      />
      {error && <SurfaceState kind="error" role="alert">Không thể đọc trạng thái vận hành hiện tại.</SurfaceState>}
      {!snapshot && loading ? <SurfaceState role="status">Đang tải các sự cố hiện hành…</SurfaceState> : items.length ? (
        <div className={styles.attentionList}>
          {items.map((item) => (
            <article className={styles.attentionItem} key={item.id} data-testid={`attention-${item.type.toLowerCase()}`}>
              <div className={styles.attentionTopline}>
                <span>{item.label}</span>
                <Status value={item.type === "CHARGER_FAULT" ? "FAULTED" : item.severity} />
              </div>
              <strong>{[item.chargerId, item.stationId && stationName(item.stationId)].filter(Boolean).join(" · ")}</strong>
              <p>{attentionDescription(item)}</p>
              <dl className={styles.compactFacts}>
                {item.requestId && <div><dt>Yêu cầu</dt><dd>{item.requestId}</dd></div>}
                {item.minute !== null && <div><dt>Thời điểm</dt><dd>{formatClockMinute(item.minute)}</dd></div>}
                <div><dt>Công việc bị ảnh hưởng</dt><dd>{item.affectedCount}</dd></div>
              </dl>
              {item.requestId && (
                <button type="button" onClick={() => onSelect(item.requestId)}>
                  Kiểm tra {item.requestId}
                </button>
              )}
              <details className={styles.notificationDetails}>
                <summary>Xem chi tiết kỹ thuật</summary>
                <code>{item.canonicalEventId}</code>
                <p>{item.message}</p>
              </details>
            </article>
          ))}
        </div>
      ) : !error && <SurfaceState>Không có mục cần xử lý ngay.</SurfaceState>}
    </section>
  );
}

function AffectedWork({ work, onSelect }) {
  return (
    <div className={styles.affectedWork} data-testid={`affected-${work.request_id}`}>
      <div>
        <strong>#{String(work.request_id).slice(0, 8).toUpperCase()}</strong>
        <span>{work.charger_id || "Chưa gán bộ sạc"} · {runtimePhaseLabel(work.phase)}</span>
      </div>
      <div className={styles.affectedFacts}>
        <span>{present(work.remaining_energy_kwh, " kWh còn lại")}</span>
        <span>Hạn {formatDatedMinute(work.energy_deadline_minute)}</span>
        <Status value={work.service_status} />
      </div>
      <button type="button" onClick={() => onSelect(work.request_id)}>Xem yêu cầu</button>
    </div>
  );
}

function NetworkNow({ snapshot, loading, error, onSelect }) {
  const stations = networkRows(snapshot);
  const minute = currentNetworkMinute(snapshot);
  return (
    <section className={styles.surface} aria-labelledby="network-title" data-testid="network-now">
      <SurfaceHeading
        eyebrow="MẠNG THỬ NGHIỆM A / B / C"
        title="Trạng thái các trạm mô phỏng"
        id="network-title"
        meta={minute === null ? null : `${snapshot?.clock?.mode === "realtime" ? "Cập nhật" : "Đồng hồ mô phỏng"}: ${formatClockMinute(minute)}${snapshot?.clock?.date ? ` · ${snapshot.clock.date.split("-").reverse().join("/")}` : ""}`}
      />
      <p className={styles.contextNote}>Các trạm A, B, C chỉ là tài nguyên của kịch bản điều phối. Danh sách trạm theo địa chỉ ở giao diện tài xế là dữ liệu tìm kiếm riêng, chưa có trạng thái vận hành trực tiếp trên màn này.</p>
      {error && <SurfaceState kind="error" role="alert">Không thể đọc trạng thái trạm và bộ sạc hiện tại.</SurfaceState>}
      {!snapshot && loading ? <SurfaceState role="status">Đang tải trạng thái vận hành…</SurfaceState> : (
        <div className={styles.stationList}>
          {stations.map((station) => (
            <article className={styles.stationRow} key={station.id} data-testid={`station-${station.id}`}>
              <div className={styles.stationHeader}>
                <div>
                  <Link href={`/operator/stations/${station.id}`}>{stationName(station.id)}</Link>
                  {station.sitePower && (
                    <span>
                      {present(station.sitePower.currentLoadKw)} / {present(station.sitePower.capacityKw)} kW
                      {station.sitePower.source && ` · ${sourceLabel(station.sitePower.source)}`}
                    </span>
                  )}
                </div>
                <Status value={station.health} />
              </div>
              <div className={styles.chargerRows}>
                {station.chargers.map((charger) => (
                  <div className={styles.chargerRow} key={charger.id}>
                    <strong>{charger.id}</strong>
                    <span>{charger.connector || "Không có đầu nối"} · {present(charger.powerKw, " kW")}</span>
                    <Status value={charger.status} />
                  </div>
                ))}
              </div>
              {station.affectedWork.length ? station.affectedWork.map((work) => (
                <AffectedWork key={`${work.request_id}-${work.charger_id}`} work={work} onSelect={onSelect} />
              )) : <p className={styles.noAffected}>Không có phiên đang hoạt động.</p>}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function CurrentProposal({ detail }) {
  if (!detail.proposalIsCurrent) {
    return <p className={styles.inlineEmpty}>Không có phương án hành động hiện hành.</p>;
  }
  const proposal = detail.proposal;
  return (
    <article className={styles.proposal} data-testid="operator-current-proposal">
      <span>PHƯƠNG ÁN HÀNH ĐỘNG HIỆN HÀNH</span>
      <h3>{stationName(proposal.station_id)}</h3>
      <p>Đề xuất không ràng buộc; chưa đặt chỗ, mở phiên sạc hoặc di chuyển phương tiện.</p>
      <details>
        <summary>Xem chi tiết kỹ thuật</summary>
        <dl className={styles.technicalFacts}>
          <div><dt>Mã phương án</dt><dd>{proposal.proposal_id}</dd></div>
          <div><dt>Phiên bản nguồn</dt><dd>{proposal.source_version}</dd></div>
          <div><dt>Mã yêu cầu</dt><dd>{proposal.request_id}</dd></div>
        </dl>
      </details>
    </article>
  );
}

function OperationsTimeline({ snapshot, requestId }) {
  const events = timelineEvents(snapshot, requestId);
  return (
    <section className={styles.detailSection} aria-labelledby="timeline-title" data-testid="operator-timeline">
      <div className={styles.detailHeading}>
        <div><span>LUỒNG SỰ KIỆN</span><h3 id="timeline-title">Bằng chứng liên quan</h3></div>
        <small>{events.length} sự kiện · chỉ {requestId}</small>
      </div>
      {events.length ? (
        <ol className={styles.timelineList}>
          {events.map((event) => (
            <li key={event.id} data-testid={`timeline-${event.type.toLowerCase()}`}>
              <div className={styles.timelineMeta}>
                <span>{formatDatedMinute(event.minute, snapshot?.clock?.anchor_date || snapshot?.clock?.date)}</span>
                <AuthorityChip authority={event.authority} />
              </div>
              <strong>{eventMessage({ type: event.type }).replace(/\.$/, "")}</strong>
              <p>{eventMessage({ type: event.type })}</p>
              <small>{[event.requestId, event.stationId && stationName(event.stationId)].filter(Boolean).join(" · ")}</small>
              {event.canonicalEventId && <details className={styles.notificationDetails}><summary>Xem chi tiết kỹ thuật</summary><code>{event.canonicalEventId}</code></details>}
            </li>
          ))}
        </ol>
      ) : <SurfaceState>Chưa có sự kiện liên quan đến yêu cầu này.</SurfaceState>}
    </section>
  );
}

function RequestSessionDetail({ snapshot, requestId, loading }) {
  const detail = requestDetail(snapshot, requestId);
  if (!requestId) {
    return (
      <section className={`${styles.surface} ${styles.detailSurface}`} aria-labelledby="detail-title" data-testid="request-detail-empty">
        <SurfaceHeading eyebrow="YÊU CẦU / PHIÊN SẠC" title="Chi tiết sự cố" id="detail-title" />
        <SurfaceState>Chọn một mục cần xử lý hoặc phiên bị ảnh hưởng để xem bằng chứng liên quan.</SurfaceState>
      </section>
    );
  }
  if (!detail) {
    return (
      <section className={`${styles.surface} ${styles.detailSurface}`} aria-labelledby="detail-title">
        <SurfaceHeading eyebrow="YÊU CẦU / PHIÊN SẠC" title={requestId} id="detail-title" />
        <SurfaceState>{loading ? "Đang tải yêu cầu…" : "Yêu cầu này không còn trong trạng thái hệ thống hiện hành."}</SurfaceState>
      </section>
    );
  }
  return (
    <section className={`${styles.surface} ${styles.detailSurface}`} aria-labelledby="detail-title" data-testid="operator-request-detail">
      <SurfaceHeading
        eyebrow="YÊU CẦU / PHIÊN SẠC"
        title={`Yêu cầu #${String(detail.requestId).slice(0, 8).toUpperCase()}`}
        id="detail-title"
        meta={detail.sourceVersion ? "Có dữ liệu nguồn hiện hành" : "Chưa có dữ liệu nguồn hiện hành"}
      />
      <div className={styles.detailBody}>
        <div className={styles.requestSummary}>
          <div><span>Yêu cầu</span><strong>{requestDescription(detail.utterance)}</strong></div>
          <div><span>Quy trình hiện tại</span><strong>{workflowLabel(detail.workflow?.stage)}</strong></div>
          <div><span>Lựa chọn của tài xế</span><strong data-testid="operator-accepted-station">{detail.acceptedStationId ? stationName(detail.acceptedStationId) : "Chưa có lựa chọn hiện hành"}</strong></div>
          <div><span>Trạng thái vận hành</span><strong>{detail.operationalState?.station_id ? stationName(detail.operationalState.station_id) : "Chưa có trạng thái vận hành"}</strong><small>{[detail.operationalState?.charger_id, serviceStatusLabel(detail.operationalState?.service_status)].filter(Boolean).join(" · ")}</small></div>
        </div>

        {detail.affectedWork.map((work) => (
          <div className={styles.disruptedStrip} key={`${work.station_id}-${work.charger_id}`} data-testid="operator-affected-work">
            <div><span>PHIÊN BỊ ẢNH HƯỞNG</span><strong>{stationName(work.station_id)} · {work.charger_id}</strong></div>
            <dl className={styles.compactFacts}>
              <div><dt>Phục vụ</dt><dd><Status value={work.service_status} /></dd></div>
              <div><dt>Giai đoạn</dt><dd>{runtimePhaseLabel(work.phase)}</dd></div>
              <div><dt>Năng lượng còn lại</dt><dd>{present(work.remaining_energy_kwh, " kWh")}</dd></div>
              <div><dt>Hạn hoàn tất</dt><dd>{formatDatedMinute(work.energy_deadline_minute, snapshot?.clock?.anchor_date || snapshot?.clock?.date)}</dd></div>
            </dl>
          </div>
        ))}

        <section className={styles.detailSection} aria-labelledby="workflow-title">
          <div className={styles.detailHeading}><div><span>QUY TRÌNH</span><h3 id="workflow-title">Lựa chọn và độ mới dữ liệu</h3></div></div>
          <div className={styles.workflowSteps}>
            {detail.workflowSteps.map((step) => (
              <div key={step.stage} data-status={step.status}>
                <span>{workflowStatusLabel(step.status)}</span>
                <strong>{workflowLabel(step.stage)}</strong>
              </div>
            ))}
          </div>
        </section>

        <section className={styles.detailSection} aria-labelledby="alternatives-title">
          <div className={styles.detailHeading}><div><span>KIỂM CHỨNG</span><h3 id="alternatives-title">Phương án thay thế đã kiểm tra</h3></div><small>{detail.alternatives.length} phương án</small></div>
          {detail.alternatives.length ? (
            <div className={styles.alternativeRows}>
              {detail.alternatives.map((offer) => (
                <div key={offer.offer_id} data-testid={`operator-alternative-${offer.station_id}`}>
                  <div><strong>{stationName(offer.station_id)}</strong><span>{offer.charger_id || "Không có bộ sạc"}</span></div>
                  <Status value={offer.status} />
                </div>
              ))}
            </div>
          ) : <p className={styles.inlineEmpty}>Không có phương án thay thế đã kiểm tra.</p>}
        </section>

        <section className={styles.detailSection} aria-labelledby="authority-title">
          <div className={styles.detailHeading}><div><span>NGUỒN DỮ LIỆU</span><h3 id="authority-title">Nguồn có thẩm quyền</h3></div></div>
          <div className={styles.authorityRows}>
            {["RUNTIME", "VERIFIER", "WORKFLOW", "AGENT"].map((authority) => (
              <div key={authority}>
                <AuthorityChip authority={authority} />
                <span>{authorityDescription(authority)}</span>
                <Status value={detail.authoritySummary[authority]?.available ? "AVAILABLE" : "NOT_AVAILABLE"} />
              </div>
            ))}
          </div>
        </section>

        <CurrentProposal detail={detail} />
        <OperationsTimeline snapshot={snapshot} requestId={requestId} />
        <Link className={styles.detailLink} href={`/operator/requests/${requestId}`}>Mở trang chi tiết đầy đủ</Link>
      </div>
    </section>
  );
}

function CopilotMessage({ message }) {
  return (
    <div className={`${styles.copilotMessage} ${message.role === "operator" ? styles.operatorMessage : styles.agentMessage}`}>
      <span>{message.role === "operator" ? "Người vận hành" : "Trợ lý P-036"}</span>
      <p>{message.text}</p>
      {message.evidence?.length > 0 && (
        <div className={styles.evidenceRefs} aria-label="Bằng chứng của câu trả lời">
          {message.evidence.map((item) => (
            <span key={item.reference}><AuthorityChip authority={item.authority} /> {item.label}</span>
          ))}
        </div>
      )}
    </div>
  );
}

function OperatorCopilot({ snapshot, requestId, attentionCount, onSnapshotRefresh }) {
  const [input, setInput] = useState("");
  const [conversations, setConversations] = useState({});
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(null);
  const sequenceRef = useRef(0);
  const activeRef = useRef({ sequence: 0, requestId: null });

  useEffect(() => {
    sequenceRef.current += 1;
    activeRef.current = { sequence: sequenceRef.current, requestId };
    setPending(false);
    setError(null);
  }, [requestId]);

  const detail = requestDetail(snapshot, requestId);
  const messages = requestId ? conversations[requestId] || [] : [];
  const suggestions = operatorSuggestions(detail, attentionCount);

  async function submit(event) {
    event?.preventDefault();
    const utterance = input.trim();
    if (!requestId) {
      setError("Chọn một yêu cầu hiện hành trước khi hỏi trợ lý.");
      return;
    }
    if (!utterance || pending) return;
    const operation = { sequence: ++sequenceRef.current, requestId };
    activeRef.current = operation;
    setConversations((current) => ({
      ...current,
      [requestId]: [...(current[requestId] || []), { role: "operator", text: utterance }],
    }));
    setInput("");
    setPending(true);
    setError(null);
    try {
      const response = await productApi("/api/product/operator/copilot", {
        method: "POST",
        body: JSON.stringify({ request_id: requestId, utterance }),
      });
      const activeContext = activeRef.current;
      if (!shouldAttachCopilotResponse(operation, activeContext)) return;
      if (response.mutated_runtime !== false) throw new Error("Trợ lý đã vi phạm chế độ chỉ đọc.");
      const evidence = copilotEvidenceRefs(response, snapshot, requestId);
      setConversations((current) => ({
        ...current,
        [requestId]: [...(current[requestId] || []), {
          role: "copilot",
          text: copilotAnswer(response.answer),
          evidence,
        }],
      }));
      await onSnapshotRefresh();
    } catch (requestError) {
      if (shouldAttachCopilotResponse(operation, activeRef.current)) {
        const message = requestError instanceof Error ? requestError.message : "Không thể hỏi trợ lý lúc này.";
        setError(message === "Không thể kết nối tới dịch vụ P-036." ? "Không thể kết nối tới máy chủ" : message);
      }
    } finally {
      if (shouldAttachCopilotResponse(operation, activeRef.current)) setPending(false);
    }
  }

  return (
    <section className={`${styles.surface} ${styles.copilotSurface}`} aria-labelledby="copilot-title" data-testid="operator-copilot">
      <SurfaceHeading eyebrow="TRỢ LÝ VẬN HÀNH · CHỈ ĐỌC" title="Giải thích dựa trên bằng chứng" id="copilot-title" meta={requestId || "Chưa chọn yêu cầu"} />
      <div className={styles.readOnlyNotice}>Chỉ đọc · Trợ lý không đặt chỗ, mở phiên, di chuyển xe hoặc giải phóng bộ sạc.</div>
      <div className={styles.copilotHistory} aria-live="polite">
        {messages.length ? messages.map((message, index) => <CopilotMessage key={`${message.role}-${index}`} message={message} />) : (
          <SurfaceState>{requestId ? `Hỏi về ${requestId}; câu trả lời sẽ kèm nguồn bằng chứng.` : "Chọn một yêu cầu trước khi hỏi trợ lý."}</SurfaceState>
        )}
        {pending && <div className={styles.copilotPending} role="status">Đang đọc bằng chứng hiện hành…</div>}
        {error && <div className={styles.copilotError} role="alert">{error}</div>}
      </div>
      {suggestions.length > 0 && (
        <div className={styles.suggestions} aria-label="Câu hỏi gợi ý">
          {suggestions.map((suggestion) => (
            <button type="button" key={suggestion} onClick={() => setInput(suggestion)} disabled={pending}>{suggestion}</button>
          ))}
        </div>
      )}
      <form className={styles.copilotComposer} onSubmit={submit}>
        <label htmlFor="operator-copilot-question">Câu hỏi cho yêu cầu hiện tại</label>
        <div>
          <textarea
            id="operator-copilot-question"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="Ví dụ: Tại sao yêu cầu này bị gián đoạn?"
            disabled={!requestId || pending}
          />
          <button type="submit" disabled={!requestId || !input.trim() || pending}>Hỏi trợ lý</button>
        </div>
      </form>
    </section>
  );
}

function PolicyComparison({ comparison, loading, error, stale }) {
  const rows = policyComparison(comparison);
  const fairness = fairnessEvidence(comparison);
  return (
    <section className={`${styles.surface} ${styles.policySurface}`} aria-labelledby="policy-title" data-testid="policy-comparison">
      <SurfaceHeading eyebrow="BẰNG CHỨNG BỐN CHÍNH SÁCH" title="So sánh cùng tập yêu cầu" id="policy-title" meta={rows.length ? `${rows.length} chính sách` : null} />
      {error && <SurfaceState kind="error" role="alert">Không thể tải bảng so sánh chính sách.</SurfaceState>}
      {stale && <div className={styles.inlineStale} role="status">Bằng chứng đánh giá bên dưới có thể đã cũ vì lần tải gần nhất thất bại.</div>}
      {!comparison && loading ? <SurfaceState role="status">Đang tải bằng chứng đánh giá…</SurfaceState> : rows.length ? (
        <>
          <div className={styles.tableScroller} tabIndex="0" role="region" aria-labelledby="policy-table-caption">
            <table>
              <caption id="policy-table-caption" className={styles.srOnly}>Bảng so sánh bốn chính sách trên cùng tập yêu cầu</caption>
              <thead><tr><th scope="col">Chính sách</th><th scope="col">Chờ trung bình</th><th scope="col">Tỷ lệ chưa phục vụ</th><th scope="col">Vi phạm bắt buộc</th><th scope="col">Cỡ mẫu</th></tr></thead>
              <tbody>{rows.map((row) => (
                <tr key={row.policy}>
                  <th scope="row">{row.label}</th>
                  <td>{present(row.averageWaitMinutes, " phút")}</td>
                  <td>{present(row.unservedRate)}</td>
                  <td>{present(row.hardConstraintViolations)}</td>
                  <td>{present(row.evidence?.denominator)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          {fairness && (
            <div className={styles.fairness}>
              <strong>So sánh công bằng trên cùng tập dữ liệu</strong>
              <div>
                <span>{fairness.sameWorkload ? "✓" : "—"} Cùng tập yêu cầu</span>
                <span>{fairness.sameConstraints ? "✓" : "—"} Cùng ràng buộc</span>
                <span>{fairness.sameAcceptanceSemantics ? "✓" : "—"} Cùng cách tính chấp nhận</span>
                <span>Cỡ mẫu: {present(fairness.sameDenominator)}</span>
              </div>
              <p>Kết quả chỉ áp dụng cho tập yêu cầu và cỡ mẫu trong dữ liệu này.</p>
              <details className={styles.notificationDetails}>
                <summary>Xem chi tiết kỹ thuật</summary>
                <p>Kịch bản: {present(fairness.scenario)} · Nguồn gốc: {present(fairness.provenance)}</p>
              </details>
            </div>
          )}
        </>
      ) : !error && <SurfaceState>Chưa có bằng chứng đánh giá.</SurfaceState>}
    </section>
  );
}

function ScenarioCenter() {
  const [catalog, setCatalog] = useState([]);
  const [scenario, setScenario] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [unavailable, setUnavailable] = useState(null);
  const requestSequence = useRef(0);
  const catalogSequence = useRef(0);

  const loadScenario = useCallback(async (scenarioId, step = 0, quiet = false) => {
    const sequence = ++requestSequence.current;
    setLoading(true);
    setError(null);
    setUnavailable(null);
    try {
      const next = await productApi(`/api/product/demo/scenarios/${scenarioId}?step=${step}`);
      if (sequence !== requestSequence.current) return;
      setScenario(next);
      setSelectedId(scenarioId);
    } catch (requestError) {
      if (sequence === requestSequence.current) {
        const message = requestError instanceof Error ? requestError.message : "Không thể tải kịch bản.";
        if (quiet) {
          setScenario(null);
          setUnavailable(message.includes("Not Found")
            ? "Scenario Center chưa có trên tiến trình API đang chạy. Hãy khởi động lại backend rồi thử lại."
            : "Scenario Center tạm thời chưa kết nối được. Các chức năng vận hành khác vẫn dùng bình thường.");
        } else {
          setError(message);
        }
      }
    } finally {
      if (sequence === requestSequence.current) setLoading(false);
    }
  }, []);

  const loadCatalog = useCallback(async () => {
    const sequence = ++catalogSequence.current;
    setLoading(true);
    setError(null);
    setUnavailable(null);
    try {
      const payload = await productApi("/api/product/demo/scenarios");
      if (sequence !== catalogSequence.current) return;
      const items = payload.scenarios || [];
      setCatalog(items);
      if (items[0]) await loadScenario(items[0].id, 0, true);
      else setUnavailable("Backend hiện chưa cung cấp kịch bản mô phỏng.");
    } catch (requestError) {
      if (sequence !== catalogSequence.current) return;
      const message = requestError instanceof Error ? requestError.message : "Không thể tải danh sách kịch bản.";
      setCatalog([]);
      setUnavailable(message.includes("Not Found")
        ? "Scenario Center chưa có trên tiến trình API đang chạy. Hãy khởi động lại backend rồi thử lại."
        : "Scenario Center tạm thời chưa kết nối được. Các chức năng vận hành khác vẫn dùng bình thường.");
    } finally {
      if (sequence === catalogSequence.current) setLoading(false);
    }
  }, [loadScenario]);

  useEffect(() => {
    loadCatalog();
  }, [loadCatalog]);

  return (
    <section className={`${styles.surface} ${styles.scenarioSurface}`} aria-labelledby="scenario-center-title" data-testid="scenario-center">
      <SurfaceHeading
        eyebrow="MÔ PHỎNG ĐIỀU PHỐI"
        title="Trung tâm kịch bản tối ưu"
        id="scenario-center-title"
        meta={scenario ? `Thời gian mô phỏng: ${formatClockMinute(scenario.current_minute)}` : null}
      />
      {catalog.length > 0 && <div className={styles.scenarioTabs} role="tablist" aria-label="Chọn kịch bản mô phỏng">
        {catalog.map((item) => (
          <button
            type="button"
            role="tab"
            aria-selected={selectedId === item.id}
            className={selectedId === item.id ? styles.scenarioTabActive : ""}
            key={item.id}
            onClick={() => loadScenario(item.id)}
            disabled={loading && selectedId === item.id}
          >
            <span>{item.icon}</span>
            <strong>{item.title}</strong>
            <small>{item.subtitle}</small>
          </button>
        ))}
      </div>}
      {error && <SurfaceState kind="error" role="alert">{error}</SurfaceState>}
      {unavailable && !scenario && (
        <div className={styles.scenarioUnavailable} role="status">
          <div><strong>Chưa tải được mô phỏng</strong><p>{unavailable}</p></div>
          <button type="button" onClick={loadCatalog} disabled={loading}>{loading ? "Đang thử lại…" : "Thử tải lại"}</button>
        </div>
      )}
      {loading && !scenario ? <SurfaceState role="status">Đang chạy bộ tối ưu và kiểm chứng kết quả…</SurfaceState> : scenario && (
        <div className={styles.scenarioBody} aria-busy={loading}>
          <div className={styles.scenarioToolbar}>
            <div>
              <strong>{scenario.icon} {scenario.title}</strong>
              <p>{scenario.summary}</p>
              <small>Kịch bản này minh họa: {scenario.objective_tags.join(" · ")}</small>
            </div>
            <div>
              <button type="button" onClick={() => loadScenario(selectedId, 0)} disabled={loading || scenario.step_index === 0}>Đặt lại</button>
              <button type="button" onClick={() => loadScenario(selectedId, scenario.step_index + 1)} disabled={loading || scenario.step_index >= scenario.max_step}>Sự kiện tiếp theo →</button>
            </div>
          </div>
          {loading && <div className={styles.scenarioProgress} role="status">P-036 đang tính lại kịch bản…</div>}
          <div className={styles.scenarioKpis}>
            <div><span>Đang sạc</span><strong>{scenario.kpis.charging_count}</strong></div>
            <div><span>Đang chờ</span><strong>{scenario.kpis.waiting_count}</strong></div>
            <div><span>Công suất</span><strong>{scenario.kpis.load_kw.toLocaleString("vi-VN")} kW</strong></div>
            <div><span>Nguy cơ trễ hạn</span><strong>{scenario.kpis.deadline_risk_count}</strong></div>
          </div>
          <div className={styles.scenarioColumns}>
            <section aria-labelledby="scenario-queue-title">
              <h3 id="scenario-queue-title">Hàng chờ / yêu cầu</h3>
              <div className={styles.scenarioList}>
                {scenario.queue.map((item) => (
                  <article key={item.request_id}>
                    <div><strong>{item.request_id}</strong><span>{item.state}</span></div>
                    <p>{item.required_energy_kwh.toLocaleString("vi-VN")} kWh · Hạn {formatClockMinute(item.deadline_minute)}</p>
                    {item.planned_start_minute !== null && <small>Bắt đầu theo lịch: {formatClockMinute(item.planned_start_minute)}</small>}
                  </article>
                ))}
              </div>
            </section>
            <section aria-labelledby="scenario-power-title">
              <h3 id="scenario-power-title">Trạm và công suất</h3>
              <div className={styles.scenarioList}>
                {scenario.stations.map((station) => (
                  <article key={station.id}>
                    <div><strong>{station.label}</strong><span>{station.load_kw.toLocaleString("vi-VN")} / {station.capacity_kw.toLocaleString("vi-VN")} kW</span></div>
                    <div className={styles.sitePowerTrack}><span style={{ width: `${Math.min(100, station.load_kw / station.capacity_kw * 100)}%` }} /></div>
                    <p>{station.note}</p>
                    {station.allocations.map((allocation) => (
                      <div className={styles.powerAllocation} key={allocation.request_id}>
                        <span>{allocation.request_id}</span>
                        <i><b style={{ width: `${Math.min(100, allocation.power_kw / station.capacity_kw * 100)}%` }} /></i>
                        <strong>{allocation.power_kw.toLocaleString("vi-VN")} kW</strong>
                      </div>
                    ))}
                  </article>
                ))}
              </div>
            </section>
            <section aria-labelledby="scenario-decision-title">
              <h3 id="scenario-decision-title">Quyết định P-036</h3>
              <div className={styles.scenarioList}>
                {scenario.decisions.map((decision) => (
                  <article className={styles.decisionCard} key={decision.request_id}>
                    <span>{decision.priority}</span>
                    <div><strong>{decision.request_id}</strong><strong>{decision.title}</strong></div>
                    <p>{decision.reason}</p>
                    <dl>
                      {decision.start_minute !== null && <div><dt>Bắt đầu</dt><dd>{formatClockMinute(decision.start_minute)}</dd></div>}
                      {decision.completion_minute !== null && <div><dt>Hoàn tất</dt><dd>{formatClockMinute(decision.completion_minute)}</dd></div>}
                      <div><dt>Deadline</dt><dd>{formatClockMinute(decision.deadline_minute)}</dd></div>
                      {decision.cost_vnd !== null && <div><dt>Chi phí ước tính</dt><dd>{formatVnd(decision.cost_vnd)}</dd></div>}
                    </dl>
                    {decision.comparison && (
                      <div className={styles.costComparison}>
                        <span>Sạc ngay <strong>{formatVnd(decision.comparison.charge_now_vnd)}</strong></span>
                        <span>Theo lịch <strong>{formatVnd(decision.comparison.optimized_vnd)}</strong></span>
                        <span>Tiết kiệm <strong>{formatVnd(decision.comparison.saving_vnd)}</strong></span>
                      </div>
                    )}
                    {decision.alternatives?.length > 0 && (
                      <div className={styles.alternatives}>
                        {decision.alternatives.map((option) => (
                          <div key={option.station_id}>
                            <strong>{option.station_id === "station-a" ? "Trạm A" : "Trạm B"}</strong>
                            <span>Đi {option.travel_minutes} phút · Chờ {option.wait_minutes} phút</span>
                            <span>Hoàn tất {formatClockMinute(option.completion_minute)} · {formatVnd(option.cost_vnd)}</span>
                          </div>
                        ))}
                      </div>
                    )}
                    <div className={decision.feasible ? styles.feasible : styles.atRisk}>{decision.feasible ? "✓ Có thể hoàn tất đúng hạn" : "Cần xử lý nguy cơ trễ hạn"}</div>
                  </article>
                ))}
              </div>
            </section>
          </div>
          <div className={styles.scenarioTimeline}>
            {scenario.timeline.map((event, index) => (
              <div className={event.minute <= scenario.current_minute ? styles.timelineReached : ""} key={`${event.minute}-${event.label}`}>
                <span>{formatClockMinute(event.minute)}</span><i /><p>{event.label}</p>{index < scenario.timeline.length - 1 && <b />}
              </div>
            ))}
          </div>
          <details className={styles.scenarioEvidence}>
            <summary>Xem chi tiết kỹ thuật</summary>
            <p>Kiểm chứng: {scenario.evidence.verification_statuses.join(", ")} · Trạng thái tối ưu: {scenario.evidence.optimization_statuses.join(", ")}{scenario.evidence.economic_proof_status ? ` · Kinh tế: ${scenario.evidence.economic_proof_status}` : ""}</p>
          </details>
        </div>
      )}
    </section>
  );
}

function DemoControls({ snapshot, pending, onAction }) {
  return (
    <details className={styles.demoControls} data-testid="operator-demo-controls">
      <summary>Điều khiển bản mô phỏng</summary>
      <p>Mọi thay đổi mô phỏng đều đi qua hệ thống vận hành, không qua trợ lý.</p>
      <div>
        <button type="button" onClick={() => onAction("reset")} disabled={pending}>Đặt lại mô phỏng</button>
        <button type="button" onClick={() => onAction("fault")} disabled={pending || snapshot?.mode === "fault"}>
          {snapshot?.mode === "fault" ? "C-02 đang lỗi" : "Kích hoạt lỗi C-02"}
        </button>
      </div>
    </details>
  );
}

export default function OperatorWorkspace() {
  const [snapshot, setSnapshot] = useState(null);
  const [comparison, setComparison] = useState(null);
  const [selectedRequestId, setSelectedRequestId] = useState(null);
  const [snapshotLoading, setSnapshotLoading] = useState(true);
  const [comparisonLoading, setComparisonLoading] = useState(true);
  const [snapshotError, setSnapshotError] = useState(null);
  const [comparisonError, setComparisonError] = useState(null);
  const [snapshotStale, setSnapshotStale] = useState(false);
  const [comparisonStale, setComparisonStale] = useState(false);
  const [demoPending, setDemoPending] = useState(false);
  const snapshotSequence = useRef(0);
  const comparisonSequence = useRef(0);

  const selectRequest = useCallback((requestId) => setSelectedRequestId(requestId), []);

  const loadSnapshot = useCallback(async () => {
    const sequence = ++snapshotSequence.current;
    setSnapshotLoading(true);
    setSnapshotError(null);
    try {
      const next = await productApi("/api/product/snapshot");
      if (sequence !== snapshotSequence.current) return null;
      setSnapshot(next);
      setSnapshotStale(false);
      setSelectedRequestId((current) => (
        current && next.requests?.some((request) => request.request_id === current)
          ? current
          : (next.request?.request_id || next.requests?.[0]?.request_id || null)
      ));
      return next;
    } catch (error) {
      if (sequence !== snapshotSequence.current) return null;
      setSnapshotError(error instanceof Error ? error.message : "Không thể tải trạng thái hệ thống.");
      setSnapshotStale(Boolean(snapshot));
      return null;
    } finally {
      if (sequence === snapshotSequence.current) setSnapshotLoading(false);
    }
  }, [snapshot]);

  const loadComparison = useCallback(async () => {
    const sequence = ++comparisonSequence.current;
    setComparisonLoading(true);
    setComparisonError(null);
    try {
      const next = await productApi("/api/product/comparison");
      if (sequence !== comparisonSequence.current) return;
      setComparison(next);
      setComparisonStale(false);
    } catch (error) {
      if (sequence !== comparisonSequence.current) return;
      setComparisonError(error instanceof Error ? error.message : "Không thể tải bảng so sánh.");
      setComparisonStale(Boolean(comparison));
    } finally {
      if (sequence === comparisonSequence.current) setComparisonLoading(false);
    }
  }, [comparison]);

  const refreshAll = useCallback(() => {
    loadSnapshot();
    loadComparison();
  }, [loadComparison, loadSnapshot]);

  useEffect(() => {
    loadSnapshot();
    loadComparison();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function demoAction(action) {
    const sequence = ++snapshotSequence.current;
    setDemoPending(true);
    setSnapshotError(null);
    try {
      const next = await productApi("/api/product/demo/control", {
        method: "POST",
        body: JSON.stringify({ action }),
      });
      if (sequence !== snapshotSequence.current) return;
      setSnapshot(next);
      setSnapshotStale(false);
      if (action === "reset") setSelectedRequestId(null);
    } catch (error) {
      if (sequence === snapshotSequence.current) {
        setSnapshotError(error instanceof Error ? error.message : "Điều khiển mô phỏng không khả dụng.");
        setSnapshotStale(Boolean(snapshot));
      }
    } finally {
      if (sequence === snapshotSequence.current) setDemoPending(false);
    }
  }

  const attention = attentionItems(snapshot);
  return (
    <Shell role="operator" onRefresh={refreshAll} refreshDisabled={snapshotLoading || demoPending}>
      <div className={styles.operatorPage}>
        <header className={styles.pageHeader}>
          <div>
            <span>KHÔNG GIAN VẬN HÀNH</span>
            <h1>Điều phối sự cố theo trạng thái thực tế</h1>
            <p>Xử lý gián đoạn, yêu cầu bị ảnh hưởng và bằng chứng hiện hành trên cùng nguồn dữ liệu với tài xế.</p>
          </div>
          <DemoControls snapshot={snapshot} pending={demoPending} onAction={demoAction} />
        </header>
        {snapshotStale && (
          <div className={styles.staleBanner} role="alert">
            <span>Dữ liệu có thể đã cũ vì lần làm mới gần nhất thất bại. Không coi dữ liệu này là trạng thái hiện hành.</span>
            <button type="button" onClick={refreshAll} disabled={snapshotLoading}>Thử tải lại</button>
          </div>
        )}
        <div className={styles.workspaceGrid}>
          <div className={styles.attentionArea}>
            <NeedsAttention snapshot={snapshot} loading={snapshotLoading} error={snapshotError} onSelect={selectRequest} />
          </div>
          <div className={styles.networkArea}>
            <NetworkNow snapshot={snapshot} loading={snapshotLoading} error={snapshotError} onSelect={selectRequest} />
          </div>
          <div className={styles.detailArea}>
            <RequestSessionDetail snapshot={snapshot} requestId={selectedRequestId} loading={snapshotLoading} />
          </div>
          <div className={styles.copilotArea}>
            <OperatorCopilot
              snapshot={snapshot}
              requestId={selectedRequestId}
              attentionCount={attention.length}
              onSnapshotRefresh={loadSnapshot}
            />
          </div>
          <div className={styles.policyArea}>
            <ScenarioCenter />
            <PolicyComparison comparison={comparison} loading={comparisonLoading} error={comparisonError} stale={comparisonStale} />
          </div>
        </div>
      </div>
    </Shell>
  );
}

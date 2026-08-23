"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Shell, Status } from "../Shell";
import {
  authorityDescription,
  copilotAnswer,
  eventMessage,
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

function present(value, suffix = "") {
  return value === null || value === undefined ? "Không có dữ liệu" : `${value}${suffix}`;
}

function AuthorityChip({ authority }) {
  return (
    <span className={styles.authorityChip} title={authorityDescription(authority)}>
      {authority}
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
    return `${item.chargerId || "Bộ sạc"} chuyển sang FAULTED. ${item.requestId || "Request liên quan"} có ${item.affectedCount} phiên bị gián đoạn cần triage.`;
  }
  if (item.type === "VERIFIED_ALTERNATIVE") {
    return `${item.requestId || "Request liên quan"} có phương án thay thế đã được Verifier xác minh; Driver vẫn phải fresh accept.`;
  }
  if (item.type === "NO_VERIFIED_ALTERNATIVE") {
    return `${item.requestId || "Request liên quan"} chưa có phương án thay thế đủ bằng chứng.`;
  }
  return item.message;
}

function NeedsAttention({ snapshot, loading, error, onSelect }) {
  const items = attentionItems(snapshot);
  return (
    <section className={`${styles.surface} ${styles.attentionSurface}`} aria-labelledby="attention-title" data-testid="needs-attention">
      <SurfaceHeading
        eyebrow="NEEDS ATTENTION"
        title="Nội dung cần xử lý"
        id="attention-title"
        meta={loading ? "Đang đọc Product state…" : `${items.length} mục hiện hành`}
      />
      {error && <SurfaceState kind="error" role="alert">Không thể đọc trạng thái vận hành hiện tại.</SurfaceState>}
      {!snapshot && loading ? <SurfaceState role="status">Đang tải các exception hiện hành…</SurfaceState> : items.length ? (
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
                {item.requestId && <div><dt>Request</dt><dd>{item.requestId}</dd></div>}
                {item.minute !== null && <div><dt>Mốc mô phỏng</dt><dd>{item.minute}</dd></div>}
                <div><dt>Công việc bị ảnh hưởng</dt><dd>{item.affectedCount}</dd></div>
              </dl>
              {item.requestId && (
                <button type="button" onClick={() => onSelect(item.requestId)}>
                  Kiểm tra {item.requestId}
                </button>
              )}
              <details className={styles.notificationDetails}>
                <summary>Evidence kỹ thuật</summary>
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
        <strong>{work.request_id}</strong>
        <span>{work.charger_id || "Chưa gán bộ sạc"} · {work.phase || "Không có pha Runtime"}</span>
      </div>
      <div className={styles.affectedFacts}>
        <span>{present(work.remaining_energy_kwh, " kWh còn lại")}</span>
        <span>Deadline {present(work.energy_deadline_minute)}</span>
        <Status value={work.service_status} />
      </div>
      <button type="button" onClick={() => onSelect(work.request_id)}>Xem request</button>
    </div>
  );
}

function NetworkNow({ snapshot, loading, error, onSelect }) {
  const stations = networkRows(snapshot);
  const minute = currentNetworkMinute(snapshot);
  return (
    <section className={styles.surface} aria-labelledby="network-title" data-testid="network-now">
      <SurfaceHeading
        eyebrow="NETWORK NOW"
        title="Trạng thái mạng hiện tại"
        id="network-title"
        meta={minute === null ? null : `Mốc mô phỏng: ${minute}`}
      />
      {error && <SurfaceState kind="error" role="alert">Không thể đọc station và charger state hiện tại.</SurfaceState>}
      {!snapshot && loading ? <SurfaceState role="status">Đang tải Runtime state…</SurfaceState> : (
        <div className={styles.stationList}>
          {stations.map((station) => (
            <article className={styles.stationRow} key={station.id} data-testid={`station-${station.id}`}>
              <div className={styles.stationHeader}>
                <div>
                  <Link href={`/operator/stations/${station.id}`}>{stationName(station.id)}</Link>
                  {station.sitePower && (
                    <span>
                      {present(station.sitePower.currentLoadKw)} / {present(station.sitePower.capacityKw)} kW
                      {station.sitePower.source && ` · ${station.sitePower.source}`}
                    </span>
                  )}
                </div>
                <Status value={station.health} />
              </div>
              <div className={styles.chargerRows}>
                {station.chargers.map((charger) => (
                  <div className={styles.chargerRow} key={charger.id}>
                    <strong>{charger.id}</strong>
                    <span>{charger.connector || "Không có connector"} · {present(charger.powerKw, " kW")}</span>
                    <Status value={charger.status} />
                  </div>
                ))}
              </div>
              {station.affectedWork.length ? station.affectedWork.map((work) => (
                <AffectedWork key={`${work.request_id}-${work.charger_id}`} work={work} onSelect={onSelect} />
              )) : <p className={styles.noAffected}>Không có runtime work đang hoạt động.</p>}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function CurrentProposal({ detail }) {
  if (!detail.proposalIsCurrent) {
    return <p className={styles.inlineEmpty}>Không có ActionProposal hiện hành.</p>;
  }
  const proposal = detail.proposal;
  return (
    <article className={styles.proposal} data-testid="operator-current-proposal">
      <span>ACTION PROPOSAL HIỆN HÀNH</span>
      <h3>{stationName(proposal.station_id)}</h3>
      <p>Đề xuất không ràng buộc; không phải đặt chỗ, commit phiên sạc hoặc di chuyển phương tiện.</p>
      <details>
        <summary>Chi tiết kỹ thuật</summary>
        <dl className={styles.technicalFacts}>
          <div><dt>Proposal ID</dt><dd>{proposal.proposal_id}</dd></div>
          <div><dt>Source version</dt><dd>{proposal.source_version}</dd></div>
          <div><dt>Request ID</dt><dd>{proposal.request_id}</dd></div>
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
        <div><span>AUTHORITY TIMELINE</span><h3 id="timeline-title">Evidence đã correlate</h3></div>
        <small>{events.length} event · chỉ {requestId}</small>
      </div>
      {events.length ? (
        <ol className={styles.timelineList}>
          {events.map((event) => (
            <li key={event.id} data-testid={`timeline-${event.type.toLowerCase()}`}>
              <div className={styles.timelineMeta}>
                <span>Mốc {present(event.minute)}</span>
                <AuthorityChip authority={event.authority} />
              </div>
              <strong>{event.type}</strong>
              <p>{eventMessage({ type: event.type })}</p>
              <small>{[event.requestId, event.stationId && stationName(event.stationId)].filter(Boolean).join(" · ")}</small>
              {event.canonicalEventId && <code>{event.canonicalEventId}</code>}
            </li>
          ))}
        </ol>
      ) : <SurfaceState>Chưa có event được correlate cho request này.</SurfaceState>}
    </section>
  );
}

function RequestSessionDetail({ snapshot, requestId, loading }) {
  const detail = requestDetail(snapshot, requestId);
  if (!requestId) {
    return (
      <section className={`${styles.surface} ${styles.detailSurface}`} aria-labelledby="detail-title" data-testid="request-detail-empty">
        <SurfaceHeading eyebrow="REQUEST / SESSION" title="Chi tiết incident" id="detail-title" />
        <SurfaceState>Chọn một mục trong Needs Attention hoặc affected work để xem evidence được correlate.</SurfaceState>
      </section>
    );
  }
  if (!detail) {
    return (
      <section className={`${styles.surface} ${styles.detailSurface}`} aria-labelledby="detail-title">
        <SurfaceHeading eyebrow="REQUEST / SESSION" title={requestId} id="detail-title" />
        <SurfaceState>{loading ? "Đang tải request…" : "Request này không còn trong Product state hiện hành."}</SurfaceState>
      </section>
    );
  }
  return (
    <section className={`${styles.surface} ${styles.detailSurface}`} aria-labelledby="detail-title" data-testid="operator-request-detail">
      <SurfaceHeading
        eyebrow="REQUEST / SESSION"
        title={detail.requestId}
        id="detail-title"
        meta={detail.sourceVersion ? `Nguồn: ${detail.sourceVersion}` : "Chưa có source version hiện hành"}
      />
      <div className={styles.detailBody}>
        <div className={styles.requestSummary}>
          <div><span>Yêu cầu</span><strong>{detail.utterance}</strong></div>
          <div><span>Workflow hiện tại</span><strong>{workflowLabel(detail.workflow?.stage)}</strong><small>{detail.workflow?.stage}</small></div>
          <div><span>Driver acceptance</span><strong data-testid="operator-accepted-station">{detail.acceptedStationId ? stationName(detail.acceptedStationId) : "Chưa có acceptance hiện hành"}</strong></div>
          <div><span>Runtime context</span><strong>{detail.operationalState?.station_id ? stationName(detail.operationalState.station_id) : "Chưa có operational state"}</strong><small>{[detail.operationalState?.charger_id, detail.operationalState?.service_status].filter(Boolean).join(" · ")}</small></div>
        </div>

        {detail.affectedWork.map((work) => (
          <div className={styles.disruptedStrip} key={`${work.station_id}-${work.charger_id}`} data-testid="operator-affected-work">
            <div><span>RUNTIME · AFFECTED WORK</span><strong>{stationName(work.station_id)} · {work.charger_id}</strong></div>
            <dl className={styles.compactFacts}>
              <div><dt>Service</dt><dd>{work.service_status}</dd></div>
              <div><dt>Phase</dt><dd>{work.phase}</dd></div>
              <div><dt>Năng lượng còn lại</dt><dd>{present(work.remaining_energy_kwh, " kWh")}</dd></div>
              <div><dt>Deadline</dt><dd>{present(work.energy_deadline_minute)}</dd></div>
            </dl>
          </div>
        ))}

        <section className={styles.detailSection} aria-labelledby="workflow-title">
          <div className={styles.detailHeading}><div><span>WORKFLOW</span><h3 id="workflow-title">Acceptance và freshness</h3></div></div>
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
          <div className={styles.detailHeading}><div><span>VERIFIER</span><h3 id="alternatives-title">Verified alternatives hiện hành</h3></div><small>{detail.alternatives.length} phương án</small></div>
          {detail.alternatives.length ? (
            <div className={styles.alternativeRows}>
              {detail.alternatives.map((offer) => (
                <div key={offer.offer_id} data-testid={`operator-alternative-${offer.station_id}`}>
                  <div><strong>{stationName(offer.station_id)}</strong><span>{offer.charger_id || "Không có charger"}</span></div>
                  <Status value={offer.status} />
                  <code>{offer.source_version}</code>
                </div>
              ))}
            </div>
          ) : <p className={styles.inlineEmpty}>Không có verified alternative hiện hành.</p>}
        </section>

        <section className={styles.detailSection} aria-labelledby="authority-title">
          <div className={styles.detailHeading}><div><span>AUTHORITY</span><h3 id="authority-title">Nguồn có thẩm quyền</h3></div></div>
          <div className={styles.authorityRows}>
            {["RUNTIME", "VERIFIER", "WORKFLOW", "AGENT"].map((authority) => (
              <div key={authority}>
                <AuthorityChip authority={authority} />
                <span>{detail.authoritySummary[authority]?.label || authorityDescription(authority)}</span>
                <Status value={detail.authoritySummary[authority]?.available ? "AVAILABLE" : "NOT_AVAILABLE"} />
              </div>
            ))}
          </div>
        </section>

        <CurrentProposal detail={detail} />
        <OperationsTimeline snapshot={snapshot} requestId={requestId} />
        <Link className={styles.detailLink} href={`/operator/requests/${requestId}`}>Mở route chi tiết đầy đủ</Link>
      </div>
    </section>
  );
}

function CopilotMessage({ message }) {
  return (
    <div className={`${styles.copilotMessage} ${message.role === "operator" ? styles.operatorMessage : styles.agentMessage}`}>
      <span>{message.role === "operator" ? "Operator" : "P-036 Copilot"}</span>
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
      setError("Chọn một request hiện hành trước khi hỏi Copilot.");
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
      if (response.mutated_runtime !== false) throw new Error("Copilot response violated read-only contract.");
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
        const message = requestError instanceof Error ? requestError.message : "Không thể hỏi Copilot lúc này.";
        setError(message === "Không thể kết nối tới dịch vụ P-036." ? "Không thể kết nối tới máy chủ" : message);
      }
    } finally {
      if (shouldAttachCopilotResponse(operation, activeRef.current)) setPending(false);
    }
  }

  return (
    <section className={`${styles.surface} ${styles.copilotSurface}`} aria-labelledby="copilot-title" data-testid="operator-copilot">
      <SurfaceHeading eyebrow="OPERATOR COPILOT · READ-ONLY" title="Giải thích dựa trên evidence" id="copilot-title" meta={requestId || "Chưa chọn request"} />
      <div className={styles.readOnlyNotice}>Read-only · Copilot không reserve, commit, admit, move, relocate hoặc release.</div>
      <div className={styles.copilotHistory} aria-live="polite">
        {messages.length ? messages.map((message, index) => <CopilotMessage key={`${message.role}-${index}`} message={message} />) : (
          <SurfaceState>{requestId ? `Hỏi về ${requestId}; câu trả lời sẽ giữ evidence refs từ Product.` : "Chọn một request trước khi hỏi Copilot."}</SurfaceState>
        )}
        {pending && <div className={styles.copilotPending} role="status">Đang đọc evidence hiện hành…</div>}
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
        <label htmlFor="operator-copilot-question">Câu hỏi cho request hiện tại</label>
        <div>
          <textarea
            id="operator-copilot-question"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="Ví dụ: Tại sao request này bị gián đoạn?"
            disabled={!requestId || pending}
          />
          <button type="submit" disabled={!requestId || !input.trim() || pending}>Hỏi Copilot</button>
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
      <SurfaceHeading eyebrow="FOUR-POLICY EVIDENCE" title="So sánh cùng workload" id="policy-title" meta={comparison?.scenario} />
      {error && <SurfaceState kind="error" role="alert">Không thể tải policy comparison.</SurfaceState>}
      {stale && <div className={styles.inlineStale} role="status">Evaluation evidence bên dưới có thể đã cũ vì lần tải gần nhất thất bại.</div>}
      {!comparison && loading ? <SurfaceState role="status">Đang tải evaluation evidence…</SurfaceState> : rows.length ? (
        <>
          <div className={styles.tableScroller} tabIndex="0" role="region" aria-labelledby="policy-table-caption">
            <table>
              <caption id="policy-table-caption" className={styles.srOnly}>Bảng so sánh bốn policy trên cùng workload</caption>
              <thead><tr><th scope="col">Policy</th><th scope="col">Wait trung bình</th><th scope="col">Unserved rate</th><th scope="col">Hard violations</th><th scope="col">Denominator</th></tr></thead>
              <tbody>{rows.map((row) => (
                <tr key={row.policy}>
                  <th scope="row">{row.label}<small>{row.policy}</small></th>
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
              <strong>So sánh công bằng theo payload</strong>
              <div>
                <span>{fairness.sameWorkload ? "✓" : "—"} Cùng workload</span>
                <span>{fairness.sameConstraints ? "✓" : "—"} Cùng constraints</span>
                <span>{fairness.sameAcceptanceSemantics ? "✓" : "—"} Cùng acceptance semantics</span>
                <span>Denominator: {present(fairness.sameDenominator)}</span>
                <span>Provenance: {present(fairness.provenance)}</span>
              </div>
              <p>Kết quả chỉ áp dụng cho workload và evidence denominator trong payload này.</p>
            </div>
          )}
        </>
      ) : !error && <SurfaceState>Chưa có evaluation evidence.</SurfaceState>}
    </section>
  );
}

function DemoControls({ snapshot, pending, onAction }) {
  return (
    <details className={styles.demoControls} data-testid="operator-demo-controls">
      <summary>Demo / Runtime control</summary>
      <p>Mutation demo đi qua Product/runtime authority, không phải Copilot.</p>
      <div>
        <button type="button" onClick={() => onAction("reset")} disabled={pending}>Reset demo</button>
        <button type="button" onClick={() => onAction("fault")} disabled={pending || snapshot?.mode === "fault"}>
          {snapshot?.mode === "fault" ? "C-02 đang FAULTED" : "Kích hoạt lỗi C-02"}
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
      setSnapshotError(error instanceof Error ? error.message : "Không thể tải Product snapshot.");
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
      setComparisonError(error instanceof Error ? error.message : "Không thể tải comparison.");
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
        setSnapshotError(error instanceof Error ? error.message : "Demo control không khả dụng.");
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
            <span>OPERATOR WORKSPACE</span>
            <h1>Điều phối exception theo Runtime truth</h1>
            <p>Triage disruption, request bị ảnh hưởng và evidence hiện hành trên cùng Product state với Driver.</p>
          </div>
          <DemoControls snapshot={snapshot} pending={demoPending} onAction={demoAction} />
        </header>
        {snapshotStale && (
          <div className={styles.staleBanner} role="alert">
            <span>Dữ liệu có thể đã cũ vì lần làm mới gần nhất thất bại. Không coi snapshot này là state hiện hành.</span>
            <button type="button" onClick={refreshAll} disabled={snapshotLoading}>Thử tải lại snapshot</button>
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
            <PolicyComparison comparison={comparison} loading={comparisonLoading} error={comparisonError} stale={comparisonStale} />
          </div>
        </div>
      </div>
    </Shell>
  );
}

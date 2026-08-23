"use client";

import {
  economicEvidence,
  formatMinute,
  formatTravel,
  hasValue,
  isOfferSelectable,
  offerStatusMeta,
  requestStatusLabel,
  stationName,
} from "../../lib/driver-view-model.mjs";
import styles from "./DriverCore.module.css";

function ChatMessage({ message }) {
  const agent = message.role === "agent";
  return (
    <article className={`${styles.message} ${agent ? styles.agentMessage : styles.driverMessage}`}>
      <div className={styles.messageAuthor}>{agent ? "P-036 Agent" : "Driver"}</div>
      <p>{message.text}</p>
      {message.evidence && <div className={styles.evidenceFooter}>VERIFIER · ECONOMICS · AGENT</div>}
    </article>
  );
}

export function RecommendationLoading({ operation }) {
  const explaining = operation === "why";
  const accepting = operation === "acceptance";
  const faulting = operation === "fault";
  const resetting = operation === "reset";
  return (
    <div className={styles.loading} role="status" aria-live="polite">
      <div className={styles.loadingPulse} aria-hidden="true" />
      <div>
        <strong>{explaining ? "Đang chuẩn bị giải thích…" : accepting ? "Đang kiểm tra lại trạng thái mới nhất…" : faulting ? "Đang kiểm tra phương án thay thế…" : resetting ? "Đang reset Demo state…" : "Đang đánh giá mạng sạc…"}</strong>
        <ul>
          <li><span>✓</span> Đã gửi yêu cầu tới Product</li>
          <li><span>●</span> {explaining ? "Đang đối chiếu phương án hiện hành" : accepting ? "Workflow đang revalidate bằng authoritative state" : faulting ? "Đang chờ Runtime transition và fresh verification" : resetting ? "Đang chờ Product xác nhận clean state" : "Đang chờ recommendation và verification"}</li>
          {!explaining && !accepting && !faulting && !resetting && <li><span>○</span> So sánh chỉ hiển thị sau khi backend phản hồi</li>}
        </ul>
      </div>
    </div>
  );
}

export function ConversationPanel({
  messages,
  input,
  onInput,
  onSubmit,
  busy,
  disabled,
  operation,
  error,
  onRetry,
  canRetry,
  onSuggestion,
  children,
}) {
  return (
    <section className={styles.conversation} aria-labelledby="conversation-title">
      <div className={styles.sectionHeading}>
        <div>
          <span>HỘI THOẠI</span>
          <h2 id="conversation-title">Nhu cầu sạc của bạn</h2>
        </div>
        <span className={styles.contextNote}>Current request · Product API</span>
      </div>

      <div className={styles.messageList} aria-live="polite">
        {messages.length === 0 ? (
          <div className={styles.welcome}>
            <span className={styles.welcomeMark} aria-hidden="true">P</span>
            <h3>Bạn cần sạc bao nhiêu năng lượng và trước thời điểm nào?</h3>
            <p>Hãy mô tả bằng ngôn ngữ tự nhiên. P-036 chỉ hiển thị phương án có bằng chứng hiện hành.</p>
            <div className={styles.suggestions} aria-label="Gợi ý yêu cầu">
              {["Tôi cần 20 kWh trước 18:00.", "Tôi cần 25 kWh trước 20:30.", "Tôi cần 20 kWh trước 18:00, ưu tiên trạm C."].map((text) => (
                <button type="button" key={text} onClick={() => onSuggestion(text)} disabled={disabled}>{text}</button>
              ))}
            </div>
          </div>
        ) : messages.map((message) => <ChatMessage key={message.id} message={message} />)}
        {busy && <RecommendationLoading operation={operation} />}
      </div>

      {error && (
        <div className={styles.errorState} role="alert">
          <div>
            <strong>Không thể kết nối tới dịch vụ P-036.</strong>
            <p>{error}</p>
          </div>
          {canRetry && <button type="button" onClick={onRetry} disabled={busy}>Thử lại</button>}
        </div>
      )}

      {children}

      <form className={styles.composer} onSubmit={onSubmit}>
        <label className={styles.srOnly} htmlFor="driver-message">Nhập yêu cầu hoặc câu hỏi cho P-036</label>
        <textarea
          id="driver-message"
          value={input}
          onChange={(event) => onInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }}
          placeholder="Ví dụ: Tôi cần 20 kWh trước 18:00, ưu tiên trạm C."
          rows={2}
          disabled={disabled}
        />
        <button type="submit" disabled={disabled || !input.trim()} aria-label="Gửi tới P-036">
          {busy ? "Đang gửi" : "Gửi"}
        </button>
      </form>
      <p className={styles.composerHint}>Enter để gửi · Shift + Enter để xuống dòng</p>
    </section>
  );
}

export function StructuredRequestDisclosure({ values, onChange, onSubmit, disabled }) {
  return (
    <details className={styles.structured}>
      <summary>Nhập nhanh bằng biểu mẫu</summary>
      <form onSubmit={onSubmit}>
        <div className={styles.formGrid}>
          <label>
            <span>Năng lượng cần sạc (kWh)</span>
            <input type="number" min="1" required value={values.energy} onChange={(event) => onChange("energy", event.target.value)} />
          </label>
          <label>
            <span>Hạn hoàn tất</span>
            <input type="time" required value={values.deadline} onChange={(event) => onChange("deadline", event.target.value)} />
          </label>
          <label>
            <span>Đầu nối</span>
            <select value={values.connector} onChange={(event) => onChange("connector", event.target.value)}>
              <option value="CCS2">CCS2</option>
              <option value="CHADEMO">CHADEMO</option>
            </select>
          </label>
          <label>
            <span>Quan hệ ưu tiên</span>
            <select value={values.preference} onChange={(event) => onChange("preference", event.target.value)}>
              <option value="ANY">Bất kỳ trạm phù hợp</option>
              <option value="PREFER">Ưu tiên một trạm</option>
              <option value="ONLY">Chỉ trạm đã chọn</option>
            </select>
          </label>
          {values.preference !== "ANY" && (
            <label className={styles.formWide}>
              <span>Trạm</span>
              <select value={values.station} onChange={(event) => onChange("station", event.target.value)}>
                <option value="station-a">Trạm A</option>
                <option value="station-b">Trạm B</option>
                <option value="station-c">Trạm C</option>
              </select>
            </label>
          )}
        </div>
        <div className={styles.formAction}>
          <button type="submit" disabled={disabled}>Gửi cùng luồng hội thoại</button>
        </div>
      </form>
    </details>
  );
}

export function CurrentDecision({ request, offers, busy, initializing }) {
  const verifiedCount = offers.filter(isOfferSelectable).length;
  const sourceVersions = [...new Set(offers.map((offer) => offer.source_version).filter(Boolean))];
  const currentStatus = request?.status === "OPTIONS_AVAILABLE" && verifiedCount === 0
    ? "Chưa có phương án đã xác minh"
    : requestStatusLabel(request?.status);
  return (
    <aside className={styles.decision} aria-labelledby="current-decision-title">
      <div className={styles.sectionHeading}>
        <div>
          <span>QUYẾT ĐỊNH HIỆN TẠI</span>
          <h2 id="current-decision-title">Trạng thái yêu cầu</h2>
        </div>
      </div>
      {busy ? (
        <div className={styles.decisionEmpty}>Đang chờ Product xuất bản trạng thái hiện hành.</div>
      ) : initializing ? (
        <div className={styles.decisionEmpty}>Đang tải trạng thái Product…</div>
      ) : request ? (
        <div className={styles.decisionBody}>
          <div className={styles.decisionStatus}>
            <span className={styles.decisionDot} aria-hidden="true" />
            <strong>{currentStatus}</strong>
          </div>
          <dl>
            <div><dt>Yêu cầu</dt><dd>{request.request_id}</dd></div>
            <div><dt>Phương án đã xác minh</dt><dd>{verifiedCount}</dd></div>
            <div><dt>Bằng chứng nguồn</dt><dd>{sourceVersions.length === 1 ? "Đồng nhất" : sourceVersions.length ? `${sourceVersions.length} versions` : "Chưa có"}</dd></div>
            {request.accepted_station_id && <div><dt>Driver choice</dt><dd>{stationName(request.accepted_station_id)}</dd></div>}
          </dl>
          {!request.proposal && verifiedCount > 0 && (
            <p>So sánh bằng chứng và trade-off trước khi chọn. Chọn một offer không phải là đặt chỗ hoặc commit.</p>
          )}
        </div>
      ) : (
        <div className={styles.decisionEmpty}>
          <strong>Chưa có quyết định hiện hành</strong>
          <p>Gửi một yêu cầu tự nhiên để bắt đầu đánh giá.</p>
        </div>
      )}
    </aside>
  );
}

function StatusBadge({ status }) {
  const meta = offerStatusMeta(status);
  return <span className={`${styles.statusBadge} ${styles[meta.tone]}`} title={meta.description}><span aria-hidden="true" />{meta.label}</span>;
}

function Metric({ label, value, emphasis = false }) {
  if (!hasValue(value)) return null;
  return <div className={emphasis ? styles.metricEmphasis : styles.metric}><span>{label}</span><strong>{value}</strong></div>;
}

function EvidenceDisclosure({ offer }) {
  const evidenceRows = [
    ["Optimization status", offer.optimization_status],
    ["Highest proven stage", offer.highest_proven_stage],
    ["Verifier", offer.verification_status],
    ["Source version", offer.source_version],
  ].filter(([, value]) => hasValue(value));
  if (!evidenceRows.length) return null;
  return (
    <details className={styles.evidence}>
      <summary>
        <span>Bằng chứng</span>
        <span>{offer.optimization_status && `Solver ${offer.optimization_status}`} {offer.verification_status && `· Verifier ${offer.verification_status}`}</span>
      </summary>
      <dl>
        {evidenceRows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      <p>Canonical values từ Product payload; không phải tuyên bố đặt chỗ hay bảo đảm thực thi.</p>
    </details>
  );
}

function OptionCard({ offer, rank, primary, onWhy, onAccept, onFocusStation, busy, selected, mapSelected }) {
  const economics = economicEvidence(offer);
  const selectable = isOfferSelectable(offer);
  const travel = formatTravel(offer.travel_minutes);
  const arrival = formatMinute(offer.arrival_minute);
  const start = formatMinute(offer.charging_start_minute);
  const completion = formatMinute(offer.completion_minute);
  return (
    <article className={`${styles.option} ${primary ? styles.optionPrimary : styles.optionAlternative} ${selected ? styles.optionSelected : ""} ${mapSelected ? styles.optionMapSelected : ""}`} aria-current={selected ? "true" : undefined} data-testid={`option-${offer.station_id}`}>
      <div className={styles.optionTopline}>
        <span>{primary ? "ĐỀ XUẤT" : `PHƯƠNG ÁN ${rank}`}</span>
        <StatusBadge status={offer.status} />
      </div>
      <div className={styles.optionTitle}>
        <div>
          <h3>{offer.station?.name || stationName(offer.station_id)}</h3>
          {offer.station?.address && <p className={styles.stationAddress}>{offer.station.address}</p>}
          <div className={styles.optionLabels}>
            {offer.recommendation_label && <strong>{offer.recommendation_label}</strong>}
            {offer.preference === "PREFERRED" && <span>Ưu tiên của bạn</span>}
            {selected && <span className={styles.selectedLabel}>Lựa chọn hiện hành</span>}
          </div>
        </div>
        {economics && (
          <div className={styles.cost}>
            <span>Chi phí điện ước tính</span>
            <strong>{economics.cost} <small>{economics.currency}</small></strong>
            {economics.rank && <small>Hạng kinh tế {economics.rank}</small>}
          </div>
        )}
      </div>
      <div className={styles.metrics}>
        <Metric label="Đi lại" value={travel} emphasis />
        <Metric label="Đường bộ" value={Number.isFinite(offer.road_distance_km) ? `${offer.road_distance_km} km` : null} />
        <Metric label="Routing" value={offer.routing_source || null} />
        <Metric label="Đến lúc" value={arrival} />
        <Metric label="Bắt đầu" value={start} />
        <Metric label="Hoàn tất" value={completion} emphasis />
        <Metric label="Bộ sạc" value={offer.charger_id} />
        <Metric label="Đầu nối" value={offer.connector} />
        <Metric label="Công suất bộ sạc" value={Number.isFinite(offer.charger_power_kw) ? `${offer.charger_power_kw} kW` : null} />
      </div>
      {economics && (
        <div className={styles.economicMeta}>
          <span>Nguồn: {economics.provenance || "Không được cung cấp"}</span>
          <span>Proof: {economics.proofState || "Không được cung cấp"}</span>
          <span>Ranking: {economics.rankingApplied ? "Đã áp dụng" : "Không áp dụng"}</span>
        </div>
      )}
      <EvidenceDisclosure offer={offer} />
      <div className={styles.optionActions}>
        {onFocusStation && <button type="button" className={styles.mapFocusButton} onClick={() => onFocusStation(offer.station_id)} disabled={busy}>Xem trên bản đồ</button>}
        <button type="button" className={styles.whyButton} onClick={() => onWhy(offer.station_id)} disabled={busy}>
          Tại sao phương án này?
        </button>
        {selectable ? (
          <button type="button" className={styles.selectButton} onClick={() => onAccept(offer.station_id)} disabled={busy}>
            Chọn {stationName(offer.station_id)}
          </button>
        ) : (
          <span className={styles.notSelectable}>Không thể chọn với trạng thái bằng chứng hiện tại</span>
        )}
      </div>
    </article>
  );
}

export function VerifiedOptions({ offers, onWhy, onAccept, busy, selectedStationId = null, recovery = false, selectedMapStationId = null, onFocusStation = null }) {
  if (!offers.length) return null;
  return (
    <section className={styles.optionsSection} aria-labelledby="verified-options-title">
      <div className={styles.optionsHeading}>
        <div>
          <span>{recovery ? "FRESH VERIFIED ALTERNATIVES" : "VERIFIED OPTIONS — TOP K"}</span>
          <h2 id="verified-options-title">{recovery ? "Phương án thay thế đã xác minh" : "So sánh phương án hiện hành"}</h2>
        </div>
        <p>{offers.length} phương án từ Product payload · {recovery ? "Driver phải chọn lại; không có vehicle movement tự động" : "chỉ phương án VERIFIED_FEASIBLE mới có thể chọn"}</p>
      </div>
      <div className={styles.optionsGrid}>
        <OptionCard offer={offers[0]} rank={1} primary onWhy={onWhy} onAccept={onAccept} onFocusStation={onFocusStation} busy={busy} selected={offers[0].station_id === selectedStationId} mapSelected={offers[0].station_id === selectedMapStationId} />
        {offers.length > 1 && (
          <div className={styles.alternatives}>
            {offers.slice(1).map((offer, index) => (
              <OptionCard key={offer.offer_id || `${offer.station_id}-${index}`} offer={offer} rank={index + 2} onWhy={onWhy} onAccept={onAccept} onFocusStation={onFocusStation} busy={busy} selected={offer.station_id === selectedStationId} mapSelected={offer.station_id === selectedMapStationId} />
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

export function EconomicComparison({ offers }) {
  const rows = offers.map((offer) => ({ offer, economics: economicEvidence(offer) })).filter((row) => row.economics);
  if (!rows.length) return null;
  return (
    <section className={styles.economicComparison} aria-labelledby="economics-title">
      <div className={styles.sectionHeading}>
        <div>
          <span>ECONOMICS</span>
          <h2 id="economics-title">Chi phí điện ước tính</h2>
        </div>
        <span className={styles.contextNote}>Evidence, không phải giá bán cho Driver</span>
      </div>
      <div className={styles.economicRows}>
        {rows.map(({ offer, economics }) => (
          <div key={offer.offer_id || offer.station_id}>
            <strong>{stationName(offer.station_id)}</strong>
            <span>{offer.recommendation_label || (offer.preference === "PREFERRED" ? "Ưu tiên của bạn" : "Phương án hợp lệ")}</span>
            <b>{economics.cost} <small>{economics.currency}</small></b>
            <small>{economics.provenance || "Không có provenance"}</small>
          </div>
        ))}
      </div>
    </section>
  );
}

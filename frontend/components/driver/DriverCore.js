"use client";

import { useRef, useState } from "react";

import {
  economicEvidence,
  formatDriverMoney,
  formatDriverNumber,
  formatMinute,
  googleMapsDirectionsUrl,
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
      <div className={styles.messageAuthor}>{agent ? "Trợ lý P-036" : "Bạn"}</div>
      <p>{message.text}</p>
      {message.evidence && <div className={styles.evidenceFooter}>ĐÃ ĐỐI CHIẾU BẰNG CHỨNG VÀ CHI PHÍ</div>}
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
        <strong>{explaining ? "Đang chuẩn bị giải thích…" : accepting ? "Đang kiểm tra lại trạng thái mới nhất…" : faulting ? "Đang kiểm tra phương án thay thế…" : resetting ? "Đang đặt lại dữ liệu thử nghiệm…" : "Đang đánh giá mạng sạc…"}</strong>
        <ul>
          <li><span>✓</span> Đã gửi yêu cầu tới hệ thống</li>
          <li><span>●</span> {explaining ? "Đang đối chiếu phương án hiện tại" : accepting ? "Đang kiểm tra lựa chọn với trạng thái mới nhất" : faulting ? "Đang chờ trạng thái vận hành và bằng chứng mới" : resetting ? "Đang chờ xác nhận dữ liệu đã được đặt lại" : "Đang tìm và kiểm tra phương án phù hợp"}</li>
          {!explaining && !accepting && !faulting && !resetting && <li><span>○</span> Kết quả so sánh sẽ xuất hiện sau khi hệ thống phản hồi</li>}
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
        <span className={styles.contextNote}>Yêu cầu hiện tại</span>
      </div>

      <div className={styles.messageList} aria-live="polite">
        {messages.length === 0 ? (
          <div className={styles.welcome}>
            <span className={styles.welcomeMark} aria-hidden="true">P</span>
            <h3>Hãy cho mình biết xe, mức pin và thời điểm bạn cần sạc xong</h3>
            <p>Bạn có thể nói tự nhiên qua nhiều lượt. Mình sẽ ghi nhớ thông tin đã có, hỏi tiếp phần còn thiếu và chỉ hiển thị phương án đã được kiểm tra khả năng phục vụ.</p>
            <div className={styles.suggestions} aria-label="Gợi ý yêu cầu">
              {["Xe tôi là VF 8 Plus, pin còn 15% và muốn sạc lên 80%.", "Tôi cần sạc xong trước 20:30.", "Tôi cần 20 kWh trước 18:00, ưu tiên trạm C."].map((text) => (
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
          placeholder="Ví dụ: Xe tôi là VF 8 Plus, pin còn 15% và muốn sạc lên 80% trước 20:30."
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
          <div className={styles.formWide}>
            <span>Phạm vi tìm kiếm</span>
            <strong>Tự động tìm các trạm phù hợp với vị trí và đầu nối</strong>
          </div>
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
          <span>YÊU CẦU HIỆN TẠI</span>
          <h2 id="current-decision-title">Trạng thái yêu cầu</h2>
        </div>
      </div>
      {busy ? (
        <div className={styles.decisionEmpty}>Đang chờ hệ thống cập nhật trạng thái hiện tại.</div>
      ) : initializing ? (
        <div className={styles.decisionEmpty}>Đang tải trạng thái yêu cầu…</div>
      ) : request ? (
        <div className={styles.decisionBody}>
          <div className={styles.decisionStatus}>
            <span className={styles.decisionDot} aria-hidden="true" />
            <strong>{currentStatus}</strong>
          </div>
          <dl>
            <div><dt>Yêu cầu</dt><dd>#{String(request.request_id).slice(0, 8).toUpperCase()}</dd></div>
            <div><dt>Phương án đã kiểm tra</dt><dd>{verifiedCount}</dd></div>
            <div><dt>Dữ liệu kiểm tra</dt><dd>{sourceVersions.length === 1 ? "Đồng nhất" : sourceVersions.length ? `${sourceVersions.length} phiên bản` : "Chưa có"}</dd></div>
            {request.accepted_station_id && <div><dt>Lựa chọn của bạn</dt><dd>{stationName(request.accepted_station_id)}</dd></div>}
          </dl>
          {!request.proposal && verifiedCount > 0 && (
            <p>Hãy so sánh thời gian, chi phí và bằng chứng trước khi chọn. Lựa chọn của bạn chưa giữ chỗ và không phải cam kết bắt đầu phiên sạc.</p>
          )}
        </div>
      ) : (
        <div className={styles.decisionEmpty}>
          <strong>Chưa có phương án hiện tại</strong>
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

function EvidenceDisclosure({ offer }) {
  const evidenceRows = [
    ["Trạng thái tối ưu", offer.optimization_status],
    ["Mức bằng chứng cao nhất", offer.highest_proven_stage],
    ["Kết quả kiểm chứng", offer.verification_status],
    ["Phiên bản nguồn", offer.source_version],
  ].filter(([, value]) => hasValue(value));
  if (!evidenceRows.length) return null;
  return (
    <details className={styles.evidence}>
      <summary>
        <span>Xem chi tiết kỹ thuật</span>
        <span>Nguồn và kết quả kiểm tra</span>
      </summary>
      <dl>
        {evidenceRows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      <p>Các giá trị kỹ thuật được giữ nguyên từ dữ liệu nguồn. Chúng không phải xác nhận đặt chỗ hay bảo đảm thực hiện phiên sạc.</p>
    </details>
  );
}
function DetailRow({ label, value }) {
  if (!hasValue(value)) return null;
  return <div><dt>{label}</dt><dd>{value}</dd></div>;
}

function OptionCard({ offer, rank, primary, onWhy, onAccept, onFocusStation, busy, selected, mapSelected, driverLocation, stationLocation }) {
  const dialogRef = useRef(null);
  const [explanation, setExplanation] = useState(null);
  const [explanationError, setExplanationError] = useState("");
  const [explaining, setExplaining] = useState(false);
  const economics = economicEvidence(offer);
  const selectable = isOfferSelectable(offer);
  const station = offer.station || stationLocation || {};
  const name = station.name || stationName(offer.station_id);
  const address = station.address || null;
  const travelMinutes = Number.isFinite(offer.travel_minutes) ? offer.travel_minutes : offer.travel_time_min;
  const travel = formatDriverNumber(travelMinutes, "phút", 0);
  const distance = formatDriverNumber(offer.road_distance_km, "km");
  const power = formatDriverNumber(offer.charger_power_kw, "kW");
  const cost = economics ? formatDriverMoney(economics.cost, economics.currency) : null;
  const arrival = formatMinute(offer.arrival_minute);
  const start = formatMinute(offer.charging_start_minute);
  const completion = formatMinute(offer.completion_minute);
  const destination = {
    latitude: Number.isFinite(station.latitude) ? station.latitude : stationLocation?.latitude,
    longitude: Number.isFinite(station.longitude) ? station.longitude : stationLocation?.longitude,
  };
  const directionsUrl = googleMapsDirectionsUrl({
    origin: driverLocation,
    destination,
    destinationLabel: [name, address].filter(Boolean).join(", "),
  });
  const openDetails = () => {
    onFocusStation?.(offer.station_id);
    dialogRef.current?.showModal();
  };
  const accept = () => {
    dialogRef.current?.close();
    onAccept(offer.station_id);
  };
  const explain = async () => {
    setExplaining(true);
    setExplanationError("");
    try {
      setExplanation(await onWhy(offer.station_id));
    } catch (error) {
      setExplanationError(error instanceof Error ? error.message : "Chưa thể tạo giải thích lúc này.");
    } finally {
      setExplaining(false);
    }
  };
  return (
    <article className={`${styles.option} ${primary ? styles.optionPrimary : styles.optionAlternative} ${selected ? styles.optionSelected : ""} ${mapSelected ? styles.optionMapSelected : ""}`} aria-current={selected ? "true" : undefined} data-map-selected={mapSelected ? "true" : "false"} data-testid={`option-${offer.station_id}`}>
      <div className={styles.optionTopline}>
        <span>{primary ? "ĐỀ XUẤT" : `PHƯƠNG ÁN ${rank}`}</span>
        {!selectable && <StatusBadge status={offer.status} />}
      </div>
      <div className={styles.optionTitle}>
        <div>
          <h3>{name}</h3>
          {address && <p className={styles.stationAddress}>{address}</p>}
        </div>
      </div>
      <div className={styles.quickFacts}>
        {(distance || travel) && <span>{[distance, travel].filter(Boolean).join(" · ")}</span>}
        {(power || offer.connector) && <span>{[power, offer.connector].filter(Boolean).join(" · ")}</span>}
      </div>
      <div className={styles.quickOutcome}>
        {completion && <div><span>Hoàn tất khoảng</span><strong>{completion}</strong></div>}
        {cost && <div><span>Chi phí ước tính</span><strong>{cost}</strong></div>}
      </div>
      <div className={styles.optionFooter}>
        <div className={styles.optionLabels}>
          {offer.recommendation_label && <strong>{offer.recommendation_label}</strong>}
          {offer.preference === "PREFERRED" && <span>Ưu tiên của bạn</span>}
          {selected && <span className={styles.selectedLabel}>Đang chọn</span>}
        </div>
        <div className={styles.optionActions}>
          <button type="button" className={styles.detailButton} onClick={openDetails} disabled={busy}>Xem chi tiết</button>
          {directionsUrl && <a className={styles.directionsButton} href={directionsUrl} target="_blank" rel="noopener noreferrer">Chỉ đường</a>}
          {selectable ? (
            <button type="button" className={styles.selectButton} onClick={accept} disabled={busy || selected} aria-label={`Chọn ${stationName(offer.station_id)}`}>
              {selected ? "Đang chọn" : "Chọn trạm"}
            </button>
          ) : (
            <span className={styles.notSelectable}>Chưa đủ thông tin để chọn phương án này</span>
          )}
        </div>
      </div>
      <dialog ref={dialogRef} className={styles.detailDialog} onClick={(event) => { if (event.target === event.currentTarget) dialogRef.current?.close(); }} aria-labelledby={`offer-detail-${offer.station_id}`}>
        <div className={styles.detailDialogPanel}>
          <header>
            <div><span>CHI TIẾT PHƯƠNG ÁN</span><h2 id={`offer-detail-${offer.station_id}`}>{name}</h2></div>
            <button type="button" className={styles.dialogClose} onClick={() => dialogRef.current?.close()} aria-label={`Đóng chi tiết ${name}`}>×</button>
          </header>
          {address && <p className={styles.dialogAddress}>{address}</p>}
          <dl className={styles.detailRows}>
            <DetailRow label="Dự kiến đến" value={arrival} />
            <DetailRow label="Dự kiến bắt đầu sạc" value={start} />
            <DetailRow label="Dự kiến sạc xong" value={completion} />
          </dl>
          <dl className={styles.detailRows}>
            <DetailRow label="Bộ sạc" value={offer.charger_id} />
            <DetailRow label="Đầu nối" value={offer.connector} />
            <DetailRow label="Công suất" value={power} />
          </dl>
          <dl className={styles.detailRows}>
            <DetailRow label="Khoảng cách" value={distance} />
            <DetailRow label="Thời gian di chuyển" value={travel ? `Khoảng ${travel}` : null} />
          </dl>
          {cost && <div className={styles.dialogCost}><span>Chi phí ước tính</span><strong>{cost}</strong></div>}
          <div className={styles.verifiedLine}><StatusBadge status={offer.status} /></div>
          <button type="button" className={styles.explainButton} onClick={explain} disabled={busy || explaining}>{explaining ? "Đang giải thích…" : "Tại sao phương án này?"}</button>
          {explanation && (
            <div className={styles.offerExplanation} role="status">
              <strong>{explanation.summary}</strong>
              <ul>{(explanation.reasons || []).map((reason) => <li key={reason}>{reason}</li>)}</ul>
              <small>{explanation.mode === "OPENAI_RESPONSES" ? "Diễn giải bởi AI từ dữ liệu đã kiểm tra" : "Diễn giải xác định từ dữ liệu đã kiểm tra"}</small>
            </div>
          )}
          {explanationError && <p className={styles.explanationError} role="alert">{explanationError}</p>}
          <EvidenceDisclosure offer={offer} />
          <footer>
            {directionsUrl && <a className={styles.directionsButton} href={directionsUrl} target="_blank" rel="noopener noreferrer">Chỉ đường</a>}
            {selectable && <button type="button" className={styles.selectButton} onClick={accept} disabled={busy || selected} aria-label={`Chọn ${stationName(offer.station_id)}`}>{selected ? "Đang chọn" : "Chọn trạm"}</button>}
          </footer>
        </div>
      </dialog>
    </article>
  );
}

export function VerifiedOptions({ offers, onWhy, onAccept, busy, selectedStationId = null, recovery = false, selectedMapStationId = null, onFocusStation = null, locationResult = null }) {
  if (!offers.length) return null;
  const candidates = new Map((locationResult?.candidates || []).map((candidate) => [candidate.station_id, candidate]));
  return (
    <section className={styles.optionsSection} aria-labelledby="verified-options-title">
      <div className={styles.optionsHeading}>
        <div>
          <span>{recovery ? "PHƯƠNG ÁN THAY THẾ ĐÃ KIỂM TRA" : "CÁC PHƯƠNG ÁN ĐÃ KIỂM TRA"}</span>
          <h2 id="verified-options-title">{recovery ? "Phương án thay thế đã kiểm tra" : "So sánh phương án hiện tại"}</h2>
        </div>
        <p>{offers.length} phương án hiện có · {recovery ? "Bạn cần chọn lại; hệ thống không tự di chuyển xe" : "chỉ phương án đã kiểm tra khả năng phục vụ mới có thể chọn"}</p>
      </div>
      <div className={styles.optionsGrid}>
        {offers.map((offer, index) => (
          <OptionCard key={offer.offer_id || `${offer.station_id}-${index}`} offer={offer} rank={index + 1} primary={index === 0} onWhy={onWhy} onAccept={onAccept} onFocusStation={onFocusStation} busy={busy} selected={offer.station_id === selectedStationId} mapSelected={offer.station_id === selectedMapStationId} driverLocation={locationResult?.driver_location} stationLocation={candidates.get(offer.station_id)} />
        ))}
      </div>
    </section>
  );
}


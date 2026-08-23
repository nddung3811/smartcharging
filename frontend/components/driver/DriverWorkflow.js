"use client";

import {
  affectedSessionFromSnapshot,
  currentProposalState,
  formatMinute,
  isRecoveryState,
  recoveryDecisionRail,
  stationName,
  verifiedDecisionRail,
} from "../../lib/driver-view-model.mjs";
import styles from "./DriverCore.module.css";

const STATUS_LABELS = {
  pending: "Chờ",
  running: "Đang xử lý",
  passed: "Đã hoàn tất",
  blocked: "Bị chặn",
  stale: "Không còn hiện hành",
};

function AuthorityChip({ children }) {
  return <span className={styles.authorityChip}>{children}</span>;
}

function DecisionRailStep({ step, last }) {
  return (
    <li className={`${styles.railStep} ${styles[`rail_${step.status}`]}`} data-testid={`rail-${step.stage.toLowerCase().replaceAll(" ", "-")}`} data-state={step.status}>
      <span className={styles.railMarker} aria-hidden="true">
        {step.status === "passed" ? "✓" : step.status === "running" ? "●" : step.status === "stale" ? "!" : "○"}
      </span>
      <div>
        <div className={styles.railStage}>{step.stage}</div>
        <strong>{step.label}</strong>
        <div className={styles.railMeta}>
          <span>{STATUS_LABELS[step.status]}</span>
          <AuthorityChip>{step.authority}</AuthorityChip>
        </div>
      </div>
      {!last && <span className={styles.railLine} aria-hidden="true" />}
    </li>
  );
}

export function VerifiedDecisionRail({ snapshot, request, offers, operation, pendingStationId }) {
  if (!request && operation !== "recommendation" && operation !== "fault") return null;
  const recovery = operation === "fault" || isRecoveryState(snapshot, request);
  const steps = recovery
    ? recoveryDecisionRail(snapshot, request, offers, operation, pendingStationId)
    : verifiedDecisionRail(request, offers, operation, pendingStationId);
  return (
    <section className={styles.workflowArtifact} aria-labelledby="decision-rail-title" data-testid="decision-rail" data-variant={recovery ? "recovery" : "verified"}>
      <div className={styles.artifactHeading}>
        <div>
          <span>{recovery ? "RECOVERY WORKFLOW" : "VERIFIED DECISION RAIL"}</span>
          <h2 id="decision-rail-title">{recovery ? "Khôi phục quyết định" : "Chuỗi quyết định có kiểm chứng"}</h2>
        </div>
      </div>
      <ol className={styles.decisionRail} aria-label={recovery ? "Các bước khôi phục" : "Các bước quyết định"}>
        {steps.map((step, index) => (
          <DecisionRailStep key={step.stage} step={step} last={index === steps.length - 1} />
        ))}
      </ol>
      <p className={styles.railFootnote}>Rail phản ánh current Product state; trạng thái đang chạy chỉ mô tả request đang chờ backend phản hồi.</p>
    </section>
  );
}

export function ActionProposalArtifact({ request, offers, hiddenDuringMutation = false }) {
  if (hiddenDuringMutation) {
    return (
      <section className={styles.proposalPending} aria-live="polite">
        <strong>Đang cập nhật trạng thái hiện hành…</strong>
        <p>ActionProposal trước không được hiển thị trong khi Runtime/Workflow đang cập nhật.</p>
      </section>
    );
  }
  const current = currentProposalState(request, offers);
  if (current.state === "none") return null;
  if (current.state === "invalidated") {
    return (
      <section className={styles.invalidatedArtifact} role="status">
        <strong>ActionProposal không còn hiện hành</strong>
        <p>Artifact không khớp current request, accepted station hoặc source version nên không được trình bày như proposal sẵn sàng.</p>
      </section>
    );
  }
  const { proposal, offer } = current;
  return (
    <section className={styles.actionProposal} aria-labelledby="action-proposal-title" data-testid="action-proposal">
      <div className={styles.proposalKicker}>ĐỀ XUẤT HÀNH ĐỘNG</div>
      <h2 id="action-proposal-title">{stationName(proposal.station_id)}{offer?.charger_id ? ` · ${offer.charger_id}` : ""}</h2>
      <div className={styles.proposalVerified}>✓ Đã xác minh lại trên trạng thái mới nhất</div>
      <p>Đây là đề xuất không ràng buộc. Việc chấp nhận không tạo đặt chỗ, không commit phiên sạc và không di chuyển phương tiện.</p>
      <details className={styles.proposalDetails}>
        <summary>Chi tiết kỹ thuật</summary>
        <dl>
          <div><dt>Request</dt><dd>{proposal.request_id}</dd></div>
          <div><dt>Proposal ID</dt><dd>{proposal.proposal_id}</dd></div>
          <div><dt>Offer identity</dt><dd>{proposal.offer_id}</dd></div>
          <div><dt>Validated at</dt><dd>{formatMinute(proposal.validated_at_minute) || proposal.validated_at_minute}</dd></div>
          <div><dt>Expires at</dt><dd>{formatMinute(proposal.expires_at_minute) || proposal.expires_at_minute}</dd></div>
          <div><dt>Source version</dt><dd>{proposal.source_version}</dd></div>
          <div><dt>Binding</dt><dd>NON_BINDING</dd></div>
        </dl>
      </details>
    </section>
  );
}

export function FaultNotice({ snapshot, request, offers = [], operation }) {
  const pending = operation === "fault" && !isRecoveryState(snapshot, request);
  const recovery = isRecoveryState(snapshot, request);
  if (!pending && !recovery) return null;
  const session = affectedSessionFromSnapshot(snapshot, request?.request_id);
  if (pending) {
    return (
      <section className={styles.faultPending} role="status" aria-live="polite">
        <strong>Demo / Runtime đang xử lý fault scenario…</strong>
        <p>Đang chờ authoritative Runtime state và verified alternatives; chưa có vehicle movement nào được giả định.</p>
      </section>
    );
  }
  return (
    <section className={styles.faultNotice} role="alert" aria-labelledby="fault-title" data-testid="fault-notice">
      <div className={styles.faultHeading}>
        <span aria-hidden="true">!</span>
        <div>
          <div>RUNTIME STATE CHANGED</div>
          <h2 id="fault-title">Trạng thái mạng đã thay đổi</h2>
        </div>
      </div>
      <p>
        {session?.charger_id || request?.current_operational_state?.charger_id || "Bộ sạc"} tại {stationName(session?.station_id || request?.current_operational_state?.station_id)} đã chuyển sang trạng thái lỗi.
        {offers.length
          ? " Lựa chọn trước đã bị invalidated; các phương án bên dưới là verified alternatives mới, không phải chuyển xe tự động."
          : " Lựa chọn trước không còn hiện hành. Chưa tìm được phương án thay thế đủ bằng chứng; hệ thống không khôi phục proposal cũ hoặc tự chọn trạm."}
      </p>
      {session && (
        <div className={styles.affectedSession} data-testid="affected-session">
          <div className={styles.sessionHeader}>
            <div>
              <span>PHIÊN BỊ ẢNH HƯỞNG</span>
              <strong>{session.request_id} · {stationName(session.station_id)} · {session.charger_id}</strong>
            </div>
            <b>{session.service_status}</b>
          </div>
          <dl>
            <div><dt>Runtime phase</dt><dd>{session.phase}</dd></div>
            <div><dt>Năng lượng còn lại</dt><dd>{session.remaining_energy_kwh} kWh</dd></div>
            <div><dt>Hạn năng lượng</dt><dd>{formatMinute(session.energy_deadline_minute)}</dd></div>
            <div><dt>Earliest start</dt><dd>{formatMinute(session.earliest_start_minute)}</dd></div>
            <div><dt>Network minute</dt><dd>{formatMinute(session.current_minute)}</dd></div>
          </dl>
        </div>
      )}
    </section>
  );
}

export function DemoControls({ mode, hasRequest, hasActiveSession = false, disabled, onFault, onReset }) {
  return (
    <details className={styles.demoControls} data-testid="demo-controls">
      <summary>Demo / Runtime controls</summary>
      <p>Các control này gọi Product/runtime authority; không phải Agent action hoặc Driver decision.</p>
      <div>
        <button type="button" onClick={onFault} disabled={disabled || !hasRequest || mode === "fault" || hasActiveSession}>
          {hasActiveSession ? "Dùng Runtime fault trong phiên đang sạc" : mode === "fault" ? "Fault scenario đang hiện hành" : "Kích hoạt lỗi bộ sạc C-02"}
        </button>
        <button type="button" onClick={onReset} disabled={disabled}>Reset demo</button>
      </div>
    </details>
  );
}

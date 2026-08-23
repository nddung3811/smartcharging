"use client";

import {
  affectedSessionFromSnapshot,
  currentProposalState,
  formatMinute,
  isRecoveryState,
  recoveryDecisionRail,
  runtimePhaseLabel,
  serviceStatusLabel,
  stationName,
  verifiedDecisionRail,
} from "../../lib/driver-view-model.mjs";
import { formatDatedMinute } from "../../lib/time-view-model.mjs";
import styles from "./DriverCore.module.css";

const STATUS_LABELS = {
  pending: "Chờ",
  running: "Đang xử lý",
  passed: "Đã hoàn tất",
  blocked: "Chưa thể tiếp tục",
  stale: "Không còn hiệu lực",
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
        <div className={styles.railStage}>{step.stageLabel || step.stage}</div>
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
          <span>{recovery ? "QUY TRÌNH TÌM PHƯƠNG ÁN THAY THẾ" : "CÁC BƯỚC KIỂM TRA PHƯƠNG ÁN"}</span>
          <h2 id="decision-rail-title">{recovery ? "Khôi phục lựa chọn" : "Quá trình kiểm tra phương án"}</h2>
        </div>
      </div>
      <ol className={styles.decisionRail} aria-label={recovery ? "Các bước khôi phục" : "Các bước quyết định"}>
        {steps.map((step, index) => (
          <DecisionRailStep key={step.stage} step={step} last={index === steps.length - 1} />
        ))}
      </ol>
      <p className={styles.railFootnote}>Các bước phản ánh trạng thái mới nhất của yêu cầu. Mục “Đang xử lý” nghĩa là hệ thống vẫn đang chờ kết quả từ bộ phận có thẩm quyền tương ứng.</p>
    </section>
  );
}

export function ActionProposalArtifact({ request, offers, hiddenDuringMutation = false }) {
  if (hiddenDuringMutation) {
    return (
      <section className={styles.proposalPending} aria-live="polite">
        <strong>Đang cập nhật trạng thái hiện hành…</strong>
        <p>Phương án trước tạm thời không được hiển thị trong khi hệ thống vận hành và quy trình đang cập nhật.</p>
      </section>
    );
  }
  const current = currentProposalState(request, offers);
  if (current.state === "none") return null;
  if (current.state === "invalidated") {
    return (
      <section className={styles.invalidatedArtifact} role="status">
        <strong>Phương án trước không còn hiệu lực</strong>
        <p>Phương án này không còn khớp với yêu cầu, trạm đã chọn hoặc phiên bản dữ liệu mới nhất nên không thể tiếp tục sử dụng.</p>
      </section>
    );
  }
  const { proposal, offer } = current;
  return (
    <section className={styles.actionProposal} aria-labelledby="action-proposal-title" data-testid="action-proposal">
      <div className={styles.proposalKicker}>PHƯƠNG ÁN TIẾP THEO</div>
      <h2 id="action-proposal-title">{stationName(proposal.station_id)}{offer?.charger_id ? ` · ${offer.charger_id}` : ""}</h2>
      <div className={styles.proposalVerified}>✓ Đã kiểm tra lại trên trạng thái mới nhất</div>
      <p>Phương án này chưa giữ chỗ. Lựa chọn của bạn không phải cam kết bắt đầu phiên sạc và không tự di chuyển xe.</p>
      <details className={styles.proposalDetails}>
        <summary>Xem chi tiết kỹ thuật</summary>
        <dl>
          <div><dt>Yêu cầu</dt><dd>{proposal.request_id}</dd></div>
          <div><dt>Mã phương án</dt><dd>{proposal.proposal_id}</dd></div>
          <div><dt>Mã lựa chọn</dt><dd>{proposal.offer_id}</dd></div>
          <div><dt>Được kiểm tra lúc</dt><dd>{formatMinute(proposal.validated_at_minute) || proposal.validated_at_minute}</dd></div>
          <div><dt>Hết hiệu lực lúc</dt><dd>{formatMinute(proposal.expires_at_minute) || proposal.expires_at_minute}</dd></div>
          <div><dt>Phiên bản nguồn</dt><dd>{proposal.source_version}</dd></div>
          <div><dt>Mức ràng buộc</dt><dd>NON_BINDING</dd></div>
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
        <strong>Đang xử lý tình huống lỗi bộ sạc…</strong>
        <p>Đang chờ trạng thái vận hành có thẩm quyền và các phương án thay thế đã kiểm tra; hệ thống không tự di chuyển xe.</p>
      </section>
    );
  }
  return (
    <section className={styles.faultNotice} role="alert" aria-labelledby="fault-title" data-testid="fault-notice">
      <div className={styles.faultHeading}>
        <span aria-hidden="true">!</span>
        <div>
          <div>TRẠNG THÁI VẬN HÀNH ĐÃ THAY ĐỔI</div>
          <h2 id="fault-title">Trạng thái mạng đã thay đổi</h2>
        </div>
      </div>
      <p>
        {session?.charger_id || request?.current_operational_state?.charger_id || "Bộ sạc"} tại {stationName(session?.station_id || request?.current_operational_state?.station_id)} đã chuyển sang trạng thái lỗi.
        {offers.length
          ? " Lựa chọn trước không còn hiệu lực; các phương án bên dưới đã được kiểm tra lại và hệ thống không tự chuyển xe."
          : " Lựa chọn trước không còn hiệu lực. Chưa tìm được phương án thay thế đủ bằng chứng; hệ thống không khôi phục phương án cũ hoặc tự chọn trạm."}
      </p>
      {session && (
        <div className={styles.affectedSession} data-testid="affected-session">
          <div className={styles.sessionHeader}>
            <div>
              <span>PHIÊN BỊ ẢNH HƯỞNG</span>
              <strong>{session.request_id} · {stationName(session.station_id)} · {session.charger_id}</strong>
            </div>
            <b>{serviceStatusLabel(session.service_status)}</b>
          </div>
          <dl>
            <div><dt>Trạng thái phiên sạc</dt><dd>{runtimePhaseLabel(session.phase)}</dd></div>
            <div><dt>Năng lượng còn lại</dt><dd>{session.remaining_energy_kwh} kWh</dd></div>
            <div><dt>Hạn năng lượng</dt><dd>{formatDatedMinute(session.energy_deadline_minute, snapshot?.clock?.anchor_date || snapshot?.clock?.date)}</dd></div>
            <div><dt>Có thể bắt đầu sớm nhất</dt><dd>{formatMinute(session.earliest_start_minute)}</dd></div>
            <div><dt>Thời điểm ghi nhận</dt><dd>{formatMinute(session.current_minute)}</dd></div>
          </dl>
        </div>
      )}
    </section>
  );
}

export function DemoControls({ mode, hasRequest, hasActiveSession = false, disabled, onFault, onReset }) {
  return (
    <details className={styles.demoControls} data-testid="demo-controls">
      <summary>Điều khiển tình huống thử nghiệm</summary>
      <p>Các nút này mô phỏng tình huống trong hệ thống vận hành; chúng không thay cho lựa chọn của người lái.</p>
      <div>
        <button type="button" onClick={onFault} disabled={disabled || !hasRequest || mode === "fault" || hasActiveSession}>
          {hasActiveSession ? "Báo lỗi trong phiên đang sạc" : mode === "fault" ? "Tình huống lỗi đang được mô phỏng" : "Kích hoạt lỗi bộ sạc C-02"}
        </button>
        <button type="button" onClick={onReset} disabled={disabled}>Đặt lại dữ liệu thử nghiệm</button>
      </div>
    </details>
  );
}

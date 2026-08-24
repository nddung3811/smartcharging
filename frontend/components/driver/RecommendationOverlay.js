"use client";

import { useEffect, useMemo, useRef } from "react";
import { formatDriverNumber } from "../../lib/driver-view-model.mjs";
import { VerifiedOptions } from "./DriverCore";
import { LocationRecommendationMap } from "./DriverIntegration";
import styles from "./DriverCore.module.css";

function deadlineLabel(value) {
  const date = new Date(value || "");
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
  }).format(date);
}

function CandidateDisclosure({ locationResult, offers, selectedStationId, onSelectStation }) {
  const candidates = locationResult?.candidates || [];
  const verified = useMemo(() => new Set(offers.map((offer) => offer.station_id)), [offers]);
  if (!candidates.length) return null;
  return (
    <details className={styles.candidateDisclosure}>
      <summary>Xem đủ {candidates.length} trạm đã khảo sát</summary>
      <div className={styles.candidateList}>
        {candidates.map((candidate, index) => (
          <button
            type="button"
            key={candidate.station_id}
            className={candidate.station_id === selectedStationId ? styles.candidateSelected : ""}
            onClick={() => onSelectStation(candidate.station_id)}
          >
            <span>{index + 1}</span>
            <span><strong>{candidate.name}</strong><small>{candidate.address || "Chưa có địa chỉ chi tiết"}</small></span>
            <span>
              <strong>{formatDriverNumber(candidate.road_distance_km, "km")}</strong>
              <small>{formatDriverNumber(candidate.travel_time_min, "phút", 0)}</small>
            </span>
            <em>{verified.has(candidate.station_id) ? "Phương án đã xác minh" : "Trạm ứng viên"}</em>
          </button>
        ))}
      </div>
    </details>
  );
}

export function RecommendationOverlay({
  request,
  offers,
  locationResult,
  busy,
  selectedStationId,
  selectedMapStationId,
  onFocusStation,
  onWhy,
  onAccept,
  recovery,
}) {
  const dialogRef = useRef(null);
  const closeButtonRef = useRef(null);
  const lastFocusRef = useRef(null);
  const runId = request?.projection?.optimization?.run_id
    || offers[0]?.source_version
    || `${request?.request_id || "request"}:${request?.version || 0}`;
  const dismissalKey = `p036.recommendation-overlay.dismissed.${request?.request_id || "none"}.${runId}`;
  const deadline = deadlineLabel(request?.projection?.canonical_request?.energy_deadline_at);

  const close = () => {
    globalThis.sessionStorage?.setItem(dismissalKey, "true");
    dialogRef.current?.close();
  };

  const open = () => {
    if (!dialogRef.current?.open) {
      lastFocusRef.current = document.activeElement;
      dialogRef.current?.showModal();
    }
  };

  useEffect(() => {
    if (!offers.length || !request?.request_id) return;
    if (globalThis.sessionStorage?.getItem(dismissalKey) === "true") return;
    open();
  }, [dismissalKey, offers.length, request?.request_id]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return undefined;
    const restoreFocus = () => lastFocusRef.current?.focus?.();
    dialog.addEventListener("close", restoreFocus);
    return () => dialog.removeEventListener("close", restoreFocus);
  }, []);

  if (!offers.length) return null;
  const verifiedCount = offers.filter((offer) => offer.status === "VERIFIED_FEASIBLE").length;
  return (
    <>
      <section className={styles.resultDock} aria-label="Kết quả tìm trạm">
        <div><span>PHƯƠNG ÁN ĐÃ SẴN SÀNG</span><strong>{verifiedCount} trạm có thể phục vụ{deadline ? ` trước ${deadline}` : ""}</strong></div>
        <button type="button" onClick={open}>Xem phương án và bản đồ</button>
      </section>
      <dialog
        ref={dialogRef}
        className={styles.recommendationOverlay}
        aria-labelledby="recommendation-overlay-title"
        onCancel={(event) => { event.preventDefault(); close(); }}
        onClick={(event) => { if (event.target === event.currentTarget) close(); }}
      >
        <div className={styles.recommendationPanel}>
          <header className={styles.recommendationHeader}>
            <div>
              <span>KẾT QUẢ TỐI ƯU MỚI NHẤT</span>
              <h2 id="recommendation-overlay-title">Đã tìm thấy {verifiedCount} trạm có thể phục vụ{deadline ? ` trước ${deadline}` : ""}</h2>
              <p>So sánh nhanh thời gian, chi phí và vị trí. Chỉ phương án đã xác minh mới có thể chọn.</p>
            </div>
            <button ref={closeButtonRef} type="button" className={styles.dialogClose} onClick={close} aria-label="Đóng danh sách phương án">×</button>
          </header>
          <div className={styles.recommendationWorkspace}>
            <div className={styles.recommendationOptions}>
              <VerifiedOptions
                offers={offers.slice(0, 3)}
                onWhy={onWhy}
                onAccept={(stationId) => { close(); onAccept(stationId); }}
                busy={busy}
                selectedStationId={selectedStationId}
                recovery={recovery}
                selectedMapStationId={selectedMapStationId}
                onFocusStation={onFocusStation}
                locationResult={locationResult}
              />
            </div>
            <div className={styles.recommendationMapPane}>
              <LocationRecommendationMap
                locationResult={locationResult}
                selectedStationId={selectedMapStationId}
                onSelectStation={onFocusStation}
              />
              <CandidateDisclosure
                locationResult={locationResult}
                offers={offers}
                selectedStationId={selectedMapStationId}
                onSelectStation={onFocusStation}
              />
            </div>
          </div>
        </div>
      </dialog>
    </>
  );
}

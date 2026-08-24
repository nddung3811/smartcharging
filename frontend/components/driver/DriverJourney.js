"use client";

import styles from "./DriverCore.module.css";

const STATUS = {
  RESERVED: "Đã giữ chỗ",
  CHECKED_IN: "Đã đến trạm",
  WAITING_FOR_CONNECTION: "Chờ kết nối",
  CONNECTED: "Đã kết nối",
  CHARGING: "Đang sạc",
  PAUSED: "Tạm dừng",
  COMPLETED: "Đã hoàn tất",
  FAULTED: "Cần hỗ trợ",
};

function dateTime(value) {
  const date = new Date(value || "");
  if (Number.isNaN(date.getTime())) return "Chưa xác định";
  return new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit",
  }).format(date);
}

function decimal(value, unit) {
  const number = Number(value);
  return Number.isFinite(number)
    ? `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 }).format(number)} ${unit}`
    : "Chưa có";
}

export function DriverJourney({
  reservation,
  chargingSession,
  notifications,
  busy,
  onCheckIn,
  onCancel,
  onStartCharging,
  onSimulate,
  onReadNotification,
}) {
  if (!reservation && !chargingSession && !notifications.length) return null;
  const progress = chargingSession
    ? Math.min(100, Math.max(0, (Number(chargingSession.delivered_energy_kwh) / Number(chargingSession.required_energy_kwh || 1)) * 100))
    : 0;
  return (
    <section className={styles.journey} aria-labelledby="driver-journey-title">
      <header className={styles.journeyHeader}>
        <div><span>HÀNH TRÌNH SẠC</span><h2 id="driver-journey-title">{STATUS[chargingSession?.status || reservation?.status] || "Đang theo dõi"}</h2></div>
        <small>{chargingSession?.source_kind === "SIMULATION" ? "Dữ liệu mô phỏng" : "Dữ liệu đã lưu"}</small>
      </header>
      <ol className={styles.journeySteps}>
        {[
          ["Đã giữ chỗ", Boolean(reservation)],
          ["Đã đến trạm", ["CHECKED_IN", "CONSUMED"].includes(reservation?.status) || Boolean(chargingSession)],
          ["Đang sạc", ["CHARGING", "PAUSED", "COMPLETED"].includes(chargingSession?.status)],
          ["Sắp hoàn tất", progress >= 90],
          ["Hoàn tất", chargingSession?.status === "COMPLETED"],
        ].map(([label, complete]) => <li key={label} data-complete={complete ? "true" : "false"}><i />{label}</li>)}
      </ol>
      {reservation && !chargingSession && (
        <div className={styles.reservationSummary}>
          <dl>
            <div><dt>Trạm</dt><dd>{reservation.station_id}</dd></div>
            <div><dt>Giờ dự kiến đến</dt><dd>{dateTime(reservation.arrival_due_at)}</dd></div>
            <div><dt>Giữ chỗ đến</dt><dd>{dateTime(reservation.hold_until)}</dd></div>
          </dl>
          {reservation.status === "RESERVED" && <div className={styles.reservationActions}><button type="button" disabled={busy} onClick={onCancel}>Hủy giữ chỗ</button><button type="button" disabled={busy} onClick={onCheckIn}>Tôi đã đến trạm</button></div>}
          {reservation.status === "CHECKED_IN" && <button type="button" disabled={busy} onClick={onStartCharging}>Bắt đầu phiên sạc</button>}
        </div>
      )}
      {chargingSession && (
        <div className={styles.chargingSummary}>
          <div className={styles.progressTrack} aria-label={`Đã sạc ${Math.round(progress)}% nhu cầu`}><i style={{ width: `${progress}%` }} /></div>
          <dl>
            <div><dt>Đã sạc</dt><dd>{decimal(chargingSession.delivered_energy_kwh, "kWh")}</dd></div>
            <div><dt>Còn lại</dt><dd>{decimal(chargingSession.remaining_energy_kwh, "kWh")}</dd></div>
            <div><dt>Công suất</dt><dd>{decimal(chargingSession.current_power_kw, "kW")}</dd></div>
            <div><dt>Dự kiến xong</dt><dd>{dateTime(chargingSession.estimated_completion_at)}</dd></div>
          </dl>
          {chargingSession.source_kind === "SIMULATION" && chargingSession.status !== "COMPLETED" && (
            <details className={styles.simulationControls}>
              <summary>Điều khiển mô phỏng</summary>
              <div>
                {chargingSession.status === "WAITING_FOR_CONNECTION" && <button type="button" onClick={() => onSimulate("CONNECTED")} disabled={busy}>Kết nối xe</button>}
                {chargingSession.status === "CONNECTED" && <button type="button" onClick={() => onSimulate("CHARGING")} disabled={busy}>Bắt đầu sạc</button>}
                {chargingSession.status === "CHARGING" && <button type="button" onClick={() => onSimulate("PROGRESS")} disabled={busy}>Tiến thêm 25%</button>}
                {chargingSession.status === "CHARGING" && <button type="button" onClick={() => onSimulate("COMPLETE")} disabled={busy}>Hoàn tất</button>}
              </div>
            </details>
          )}
        </div>
      )}
      {notifications.length > 0 && (
        <details className={styles.notificationCenter} open>
          <summary>Thông báo <strong>{notifications.filter((item) => item.status === "UNREAD").length}</strong></summary>
          <div>{notifications.slice(0, 5).map((item) => (
            <button type="button" key={item.notification_id} onClick={() => onReadNotification(item.notification_id)} data-read={item.status === "READ" ? "true" : "false"}>
              <strong>{item.title}</strong><span>{item.body}</span>
            </button>
          ))}</div>
        </details>
      )}
    </section>
  );
}

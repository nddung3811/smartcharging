"use client";

import Image from "next/image";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { loadHomeDashboard } from "@/lib/home-dashboard";
import { vehicleImage } from "@/lib/vehicle-image";

function formatTime(value) {
  if (!value) return "Chưa xác định";
  return new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit",
  }).format(new Date(value));
}

function formatCurrency(value) {
  return new Intl.NumberFormat("vi-VN", { style: "currency", currency: "VND", maximumFractionDigits: 0 }).format(value || 0);
}

function formatPower(value) {
  const power = Number(value);
  if (!Number.isFinite(power)) return "Đang cập nhật công suất";
  return `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 }).format(power)} kW`;
}

function formatRemainingTime(session) {
  const remainingMinutes = Number(session.remaining_minutes ?? session.estimated_remaining_minutes);
  if (Number.isFinite(remainingMinutes) && remainingMinutes > 0) {
    if (remainingMinutes < 60) return `Còn ${Math.ceil(remainingMinutes)} phút`;
    const hours = Math.floor(remainingMinutes / 60);
    const minutes = Math.ceil(remainingMinutes % 60);
    return `Còn ${hours} giờ${minutes ? ` ${minutes} phút` : ""}`;
  }
  if (!session.estimated_completion_at) return "";
  const milliseconds = new Date(session.estimated_completion_at).getTime() - Date.now();
  if (!Number.isFinite(milliseconds) || milliseconds <= 0) return "";
  return formatRemainingTime({ remaining_minutes: milliseconds / 60_000 });
}

function greetingName(user) {
  const name = String(user?.full_name || "").trim();
  return name ? name.split(/\s+/).at(-1) : "bạn";
}

export default function ResidentHomePage() {
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [location, setLocation] = useState(null);
  const [selectedVehicleId, setSelectedVehicleId] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      let agentState = null;
      try {
        agentState = JSON.parse(localStorage.getItem("smartcharging:agent-stations") || "null");
      } catch {
        // Invalid optional client cache is ignored.
      }
      const result = await loadHomeDashboard({
        latitude: location?.latitude,
        longitude: location?.longitude,
        selectedVehicleId,
        agentState,
      });
      setData(result);
    } catch (loadError) {
      setError(loadError.message || "Không thể tải Trang chủ.");
    } finally {
      setLoading(false);
    }
  }, [location, selectedVehicleId]);

  useEffect(() => {
    try {
      setLocation(JSON.parse(localStorage.getItem("smartcharging:last-location") || "null"));
    } catch {
      setLocation(null);
    }
    setSelectedVehicleId(localStorage.getItem("smartcharging:selected-vehicle") || "");
    const onLocation = (event) => setLocation(event.detail || null);
    const onDenied = () => setLocation(null);
    const onVehicle = (event) => setSelectedVehicleId(event.detail?.vehicleId || "");
    window.addEventListener("smartcharging:location-updated", onLocation);
    window.addEventListener("smartcharging:location-denied", onDenied);
    window.addEventListener("smartcharging:vehicle-selected", onVehicle);
    return () => {
      window.removeEventListener("smartcharging:location-updated", onLocation);
      window.removeEventListener("smartcharging:location-denied", onDenied);
      window.removeEventListener("smartcharging:vehicle-selected", onVehicle);
    };
  }, []);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const refresh = () => load();
    window.addEventListener("smartcharging:vehicle-soc-updated", refresh);
    return () => window.removeEventListener("smartcharging:vehicle-soc-updated", refresh);
  }, [load]);

  if (loading && !data) return <HomeSkeleton />;
  if (error && !data) {
    return (
      <section className="home-page home-state-page" aria-live="polite">
        <span className="home-state-icon" aria-hidden="true">!</span>
        <h1>Chưa thể tải Trang chủ</h1>
        <p>{error}</p>
        <button type="button" className="button button-primary" onClick={load}>Thử lại</button>
      </section>
    );
  }

  const vehicle = data?.vehicle;
  const activeSessions = data?.activeSessions || (data?.activeSession ? [data.activeSession] : []);
  const nextSchedule = data?.nextSchedule;
  return (
    <div className="home-page">
      <header className="home-greeting">
        <p>Xin chào, {greetingName(user)}</p>
        <h1>Hôm nay bạn muốn đi đâu?</h1>
      </header>

      <section className="home-section" aria-labelledby="home-charge-title">
        <div className="home-section-head">
          <div>
            <span className={`home-section-kicker home-charge-kicker${activeSessions.length ? " is-active" : ""}`}>
              {activeSessions.length ? "ĐANG SẠC" : "SẠC XE"}
            </span>
            <h2 id="home-charge-title">{activeSessions.length ? `${activeSessions.length} phiên đang sạc` : "Lịch sạc tiếp theo"}</h2>
          </div>
          {!activeSessions.length && <Link href="/dashboard/charging">Xem tất cả</Link>}
        </div>
        {activeSessions.length ? (
          <div className="home-active-sessions">
            {activeSessions.map((session) => (
              <Link href="/dashboard/charging" className="home-active-session" key={session.id}>
                <Image
                  src={vehicleImage(session.vehicle || vehicle)}
                  alt=""
                  width={144}
                  height={81}
                />
                <div className="home-active-session-copy">
                  <div className="home-active-session-head">
                    <div>
                      <strong>{session.vehicle?.vehicle_model?.display_name || "Xe điện của bạn"}</strong>
                      <span>{session.station?.name || "Trạm sạc hiện tại"}</span>
                    </div>
                    <strong>{Math.round(Number(session.current_soc ?? session.vehicle?.current_soc ?? 0))}%</strong>
                  </div>
                  <div
                    className="home-charge-progress"
                    role="progressbar"
                    aria-label={`Mức pin ${session.vehicle?.vehicle_model?.display_name || "xe điện"}`}
                    aria-valuemin="0"
                    aria-valuemax="100"
                    aria-valuenow={Math.round(Number(session.current_soc ?? session.vehicle?.current_soc ?? 0))}
                  >
                    <i style={{ width: `${Math.min(100, Math.max(0, Number(session.current_soc ?? session.vehicle?.current_soc ?? 0)))}%` }} />
                  </div>
                  <div className="home-active-session-meta">
                    <span>{formatPower(session.current_power_kw)}</span>
                    {formatRemainingTime(session) && <span>{formatRemainingTime(session)}</span>}
                  </div>
                </div>
              </Link>
            ))}
            <Link className="home-all-sessions" href="/dashboard/charging">Xem tất cả phiên sạc<span aria-hidden="true">›</span></Link>
          </div>
        ) : nextSchedule ? (
          <Link href="/dashboard/charging" className="home-charge-card">
            <div className="home-charge-date"><strong>{new Date(nextSchedule.planned_start_time).getDate()}</strong><span>THÁNG {new Date(nextSchedule.planned_start_time).getMonth() + 1}</span></div>
            <div><strong>{nextSchedule.station?.name || "Trạm đã chọn"}</strong><span>{formatTime(nextSchedule.planned_start_time)} · Dự kiến {Math.round(Number(nextSchedule.expected_final_soc))}%</span></div>
            <span className="home-chevron" aria-hidden="true">›</span>
          </Link>
        ) : (
          <div className="home-empty-card home-empty-charge">
            <span className="home-empty-charge-icon" aria-hidden="true" />
            <div><strong>Chưa có lịch sạc</strong><p>Tìm trạm và tạo kế hoạch phù hợp với lịch trình của bạn.</p></div>
            <Link className="home-inline-action" href="/dashboard">Lập kế hoạch</Link>
          </div>
        )}
      </section>

      <section className="home-section home-vehicle-section" aria-labelledby="home-vehicle-title">
        <div className="home-section-head home-compact-section-head">
          <h2 id="home-vehicle-title" className="home-section-kicker">XE CỦA TÔI</h2>
          {vehicle && <Link href="/dashboard/vehicles">Xem tất cả</Link>}
        </div>
        {vehicle ? (
          <article className="home-vehicle-card">
            <span className="home-default-badge">Mặc định</span>
            <Image src={vehicleImage(vehicle)} alt={vehicle.vehicle_model?.display_name || "Xe điện"} width={260} height={146} priority />
            <div className="home-vehicle-copy">
              <h2>{vehicle.vehicle_model?.display_name || "Xe điện của bạn"}</h2>
              <div className="home-vehicle-metrics">
                {vehicle.soc != null && (
                  <span className="home-vehicle-metric home-vehicle-battery">
                    <i aria-hidden="true" /><strong>{Math.round(vehicle.soc)}%</strong><small>Pin</small>
                  </span>
                )}
                {vehicle.estimatedRangeKm != null && (
                  <span className="home-vehicle-metric home-vehicle-range">
                    <i aria-hidden="true" /><strong>~{vehicle.estimatedRangeKm} km</strong><small>Quãng đường ước tính</small>
                  </span>
                )}
              </div>
            </div>
          </article>
        ) : (
          <div className="home-empty-card home-empty-vehicle">
            <div><strong>Thêm xe để bắt đầu</strong><p>Thông tin pin và kế hoạch sạc sẽ xuất hiện tại đây.</p></div>
            <Link className="home-inline-action" href="/dashboard/vehicles">Thêm xe</Link>
          </div>
        )}
      </section>

      <section className="home-section" aria-labelledby="home-assistant-title">
        <div className="home-section-head home-compact-section-head">
          <h2 id="home-assistant-title" className="home-section-kicker">GỢI Ý TỪ TRỢ LÝ</h2>
        </div>
        <div className="home-assistant-card">
          <div className="home-assistant-mark" aria-hidden="true">✦</div>
          <div>
            <span className="home-card-eyebrow">{data.assistant.eyebrow}</span>
            <h2>{data.assistant.title}</h2>
            <p>{data.assistant.description}</p>
            {data.assistant.source === "mock" && <small className="home-mock-note">Nội dung hướng dẫn mẫu</small>}
          </div>
          <button type="button" onClick={() => window.dispatchEvent(new Event("smartcharging:open-chat"))}>{data.assistant.actionLabel}<span aria-hidden="true">→</span></button>
        </div>
      </section>

      <section className="home-section" aria-labelledby="home-nearby-title">
        <div className="home-section-head home-nearby-head">
          <h2 id="home-nearby-title" className="home-section-kicker">TRẠM GẦN BẠN</h2>
          <Link href="/dashboard">Xem bản đồ</Link>
        </div>
        {data.nearbyStations.length ? (
          <div className="home-station-list">
            {data.nearbyStations.map((station) => (
              <Link key={station.id} href="/dashboard" className="home-station-card">
                <span className="home-station-pin" aria-hidden="true">⌖</span>
                <div className="home-station-content">
                  <strong className="home-station-name">{station.name}</strong>
                  <span className="home-station-route">
                    {station.distanceKm != null ? `${station.distanceKm.toFixed(1)} km` : "— km"}
                    {" · "}
                    {station.durationMinutes != null ? `${Math.round(station.durationMinutes)} phút` : "— phút"}
                  </span>
                  <small className="home-station-capacity">
                    <b>{station.availableConnectors}/{station.totalConnectors || "—"} cổng trống</b>
                    <span>{` · ${station.maxPowerKw != null ? `${station.maxPowerKw} kW` : "— kW"}`}</span>
                  </small>
                </div>
              </Link>
            ))}
          </div>
        ) : (
          <div className="home-empty-card home-empty-nearby">
            <div><strong>{data.hasLocation ? "Chưa tìm thấy trạm gần đây" : "Bật vị trí để xem trạm gần bạn"}</strong><p>{data.hasLocation ? "Bạn vẫn có thể mở bản đồ và tìm theo khu vực khác." : "Bạn vẫn có thể tìm kiếm trạm thủ công trên bản đồ."}</p></div>
            <Link className="home-inline-action" href="/dashboard">Mở bản đồ</Link>
          </div>
        )}
      </section>

      <section className="home-section home-stats" aria-labelledby="home-stats-title">
        <div className="home-section-head"><div><span className="home-section-kicker">TỔNG QUAN</span><h2 id="home-stats-title">Hoạt động sạc</h2></div></div>
        <div className="home-stats-grid">
          <div><span>⚡</span><strong>{data.quickStats.energyKwh.toFixed(1)} kWh</strong><small>Năng lượng đã sạc</small></div>
          <div><span>◷</span><strong>{Math.round(data.quickStats.durationMinutes / 60)} giờ</strong><small>Thời gian sạc</small></div>
          <div><span>✓</span><strong>{data.quickStats.sessions}</strong><small>Phiên hoàn thành</small></div>
          <div><span>₫</span><strong>{formatCurrency(data.quickStats.totalCost)}</strong><small>Tổng chi phí</small></div>
        </div>
      </section>
    </div>
  );
}

function HomeSkeleton() {
  return (
    <div className="home-page home-skeleton" aria-busy="true" aria-label="Đang tải Trang chủ">
      <div className="home-skeleton-line short" /><div className="home-skeleton-line title" />
      <div className="home-skeleton-block vehicle" />
      <div className="home-skeleton-line title" /><div className="home-skeleton-block" />
      <div className="home-skeleton-block assistant" />
      <div className="home-skeleton-line title" /><div className="home-skeleton-row"><i /><i /></div>
    </div>
  );
}

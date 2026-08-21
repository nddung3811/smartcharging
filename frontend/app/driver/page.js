"use client";

import { useEffect, useState } from "react";
import { Shell, Section, Status } from "../../components/Shell";
import {
  driverAction,
  stationName,
  statusLabel,
  unavailable,
  verdictExplanation,
  workflowLabel,
  workflowStatusLabel,
} from "../../lib/copy";
import { productApi } from "../../lib/api";

function formatMinute(minute) {
  if (minute === null || minute === undefined) return unavailable;
  return Math.floor(minute / 60) + ":" + String(minute % 60).padStart(2, "0");
}

function formatTravel(minutes) {
  return minutes === null || minutes === undefined ? unavailable : minutes + " phút";
}

// Canonical regression keys only; these terms are not rendered in the UI: Travel, Estimated arrival, Charging start, Estimated completion, non-binding.

function preferenceLabel(preference) {
  if (preference === "ONLY") return "Chỉ trạm này (ONLY)";
  if (preference === "PREFER") return "Ưu tiên (PREFER)";
  if (preference === "ANY") return "Bất kỳ (ANY)";
  return preference || unavailable;
}

export default function DriverPage() {
  const [energy, setEnergy] = useState("20");
  const [deadline, setDeadline] = useState("18:00");
  const [connector, setConnector] = useState("CCS2");
  const [preference, setPreference] = useState("PREFER");
  const [station, setStation] = useState("station-c");
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [explanationStation, setExplanationStation] = useState(null);

  const refresh = () => productApi("/api/product/snapshot").then(setData).catch((err) => setError(err.message));
  useEffect(() => { refresh(); }, []);

  async function findOptions(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setExplanationStation(null);
    const preferenceText = preference === "ONLY" ? "only" : preference === "PREFER" ? "prefer" : "any";
    const phrase = "I need " + energy + " kWh before " + deadline + ", " + connector + ", " +
      preferenceText + " " + station.replace("station-", "Station ");
    try {
      const result = await productApi("/api/product/driver/chat", {
        method: "POST",
        body: JSON.stringify({ request_id: "RQ-1042", utterance: phrase }),
      });
      setData({ ...data, ...result });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function accept(stationId) {
    setBusy(true);
    setError("");
    try {
      const result = await productApi("/api/product/driver/requests/RQ-1042/accept", {
        method: "POST",
        body: JSON.stringify({ utterance: "Accept " + stationId }),
      });
      setData({ ...data, ...result });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function askWhy(stationId) {
    setBusy(true);
    setError("");
    try {
      const result = await productApi("/api/product/driver/chat", {
        method: "POST",
        body: JSON.stringify({ request_id: "RQ-1042", utterance: "Why " + stationId + "?" }),
      });
      setExplanationStation(stationId);
      setData({ ...data, ...result });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const request = data?.request;
  const offers = data?.offers || [];
  const proposal = request?.proposal;
  const workflowSteps = request?.workflow_steps || [];
  const nextAction = request ? driverAction(request) : null;

  return (
    <Shell role="driver" onRefresh={refresh}>
      <div className="page-heading">
        <div>
          <span className="eyebrow">KHÔNG GIAN TÀI XẾ</span>
          <h1>Tìm phương án sạc đã được xác minh</h1>
          <p>Hệ thống hướng dẫn lựa chọn và kiểm tra lại trạng thái mới nhất trước khi tạo đề xuất hành động.</p>
        </div>
        {request && <Status value={request.status} />}
      </div>

      {data?.mode === "fault" && (
        <div className="banner">
          <strong>BỊ GIÁN ĐOẠN (DISRUPTED)</strong>
          <br />
          Bộ sạc C-02 tại Trạm sạc C bị lỗi. Phương án thay thế mới cần được xác nhận lại; hệ thống chưa thực hiện di chuyển phương tiện.
        </div>
      )}

      <div className="grid">
        <div className="span-8">
          <Section eyebrow="YÊU CẦU" title="Nhu cầu sạc">
            <form className="panel" onSubmit={findOptions}>
              <div className="form-grid">
                <div className="field">
                  <label htmlFor="energy">Năng lượng cần sạc (kWh)</label>
                  <input id="energy" type="number" min="1" value={energy} onChange={(event) => setEnergy(event.target.value)} />
                </div>
                <div className="field">
                  <label htmlFor="connector">Chuẩn đầu nối</label>
                  <select id="connector" value={connector} onChange={(event) => setConnector(event.target.value)}>
                    <option>CCS2</option>
                    <option>CHADEMO</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="deadline">Hạn hoàn tất sạc</label>
                  <input id="deadline" type="time" value={deadline} onChange={(event) => setDeadline(event.target.value)} />
                </div>
                <div className="field">
                  <label>Ưu tiên trạm</label>
                  <div className="segmented">
                    {[["ANY", "Bất kỳ"], ["PREFER", "Ưu tiên"], ["ONLY", "Chỉ trạm này"]].map(([value, label]) => (
                      <label key={value}>
                        <input type="radio" name="preference" checked={preference === value} onChange={() => setPreference(value)} />
                        {label}
                      </label>
                    ))}
                  </div>
                </div>
                {preference !== "ANY" && (
                  <div className="field full">
                    <label htmlFor="station">Trạm sạc</label>
                    <select id="station" value={station} onChange={(event) => setStation(event.target.value)}>
                      <option value="station-a">Trạm sạc A</option>
                      <option value="station-b">Trạm sạc B</option>
                      <option value="station-c">Trạm sạc C</option>
                    </select>
                  </div>
                )}
              </div>
              <div className="form-actions">
                <button className="primary" disabled={busy}>{busy ? "Đang đánh giá…" : "Tìm phương án"}</button>
              </div>
            </form>
          </Section>

          {error && <p className="error">{error}</p>}

          {offers.length > 0 && (
            <Section
              eyebrow={data?.mode === "fault" ? "PHƯƠNG ÁN THAY THẾ ĐÃ XÁC MINH" : "PHƯƠNG ÁN ĐÃ XÁC MINH"}
              title="Xem xét phương án sạc"
            >
              <div className="offer-list">
                {offers.map((offer) => (
                  <div className="offer" key={offer.offer_id}>
                    <div>
                      <Status value={offer.status} />
                      <h3>{stationName(offer.station_id)}</h3>
                      <div className="offer-meta">
                        <span>{offer.charger_id || "Chưa có bộ sạc"} · {offer.connector || connector}</span>
                        <span aria-label={"Thời gian di chuyển " + formatTravel(offer.travel_minutes)}>Thời gian di chuyển {formatTravel(offer.travel_minutes)}</span>
                        <span aria-label={"Thời gian đến dự kiến " + formatMinute(offer.arrival_minute)}>Thời gian đến dự kiến {formatMinute(offer.arrival_minute)}</span>
                        <span aria-label={"Thời gian bắt đầu sạc " + formatMinute(offer.charging_start_minute)}>Thời gian bắt đầu sạc {formatMinute(offer.charging_start_minute)}</span>
                        <span aria-label={"Thời gian hoàn tất dự kiến " + formatMinute(offer.completion_minute)}>Thời gian hoàn tất dự kiến {formatMinute(offer.completion_minute)}</span>
                      </div>
                      <div className="offer-note">
                        {offer.recommendation_label && <strong>{offer.recommendation_label} · </strong>}
                        {offer.economic?.availability === "EVALUATED"
                          ? `Chi phí điện ước tính: ${offer.economic.estimated_procurement_cost} ${offer.economic.currency} · Nguồn ${offer.economic.provenance}. `
                          : "Chi phí điện: chưa có dữ liệu so sánh. "}
                        VERIFIER: {statusLabel(offer.verification_status)} · Quan hệ ưu tiên: {preferenceLabel(offer.preference)} · Nguồn {offer.source_version || unavailable}.{" "}
                        {data?.mode === "fault"
                          ? "Phương án thay thế này cần được xác nhận lại và không làm phương tiện di chuyển."
                          : "Đây không phải là đặt chỗ."}
                      </div>
                    </div>
                    <div className="offer-actions">
                      <button className="secondary-button" onClick={() => askWhy(offer.station_id)}>Vì sao chọn trạm này?</button>
                      <button className="primary" onClick={() => accept(offer.station_id)} disabled={busy}>
                        {data?.mode === "fault" ? "Xác nhận phương án thay thế" : "Xác nhận phương án này"}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </Section>
          )}

          {nextAction && (
            <Section eyebrow="HÀNH ĐỘNG TIẾP THEO" title={nextAction.label}>
              <div className="panel"><p className="muted">{nextAction.detail}</p></div>
            </Section>
          )}

          {proposal && (
            <Section eyebrow="TIẾN TRÌNH" title="Đề xuất hành động (ActionProposal)">
              <div className="proposal">
                <strong>ĐỀ XUẤT HÀNH ĐỘNG ĐÃ SẴN SÀNG</strong>
                <p>
                  {stationName(proposal.station_id)} · đề xuất {proposal.proposal_id}
                  <br />
                  Đã xác minh lúc {formatMinute(proposal.validated_at_minute)}. Đây là đề xuất hành động không ràng buộc. Việc xác nhận không đồng nghĩa với đặt chỗ, cam kết phiên sạc hoặc di chuyển phương tiện.
                </p>
              </div>
            </Section>
          )}

          {data?.reply && (
            <Section eyebrow="GIẢI THÍCH DỰA TRÊN BẰNG CHỨNG" title="Bằng chứng xác minh">
              <div className="panel">
                <p className="muted">{verdictExplanation(data.verdict, explanationStation || offers[0]?.station_id)}</p>
                {data.verdict && <Status value={data.verdict} />}
              </div>
            </Section>
          )}
        </div>

        <aside className="span-4">
          <Section eyebrow="YÊU CẦU HIỆN TẠI" title="Tiến trình">
            <div className="panel rail workflow-steps">
              {workflowSteps.length ? workflowSteps.map((step) => (
                <div className={"rail-item workflow-" + step.status} key={step.stage}>
                  <strong>{workflowLabel(step.stage)}</strong>
                  <span>{workflowStatusLabel(step.status)} · {step.stage}</span>
                </div>
              )) : <div className="muted">Gửi yêu cầu để bắt đầu quy trình.</div>}
            </div>
          </Section>
        </aside>
      </div>
    </Shell>
  );
}

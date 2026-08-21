"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Shell, Section, Status } from "../../components/Shell";
import { copilotAnswer, eventMessage, notificationMessage, stationDisplayName } from "../../lib/copy";
import { productApi } from "../../lib/api";

export default function OperatorPage() {
  const [data, setData] = useState(null);
  const [comparison, setComparison] = useState(null);
  const [copilot, setCopilot] = useState(false);
  const [answer, setAnswer] = useState(null);

  const load = () => Promise.all([productApi("/api/product/snapshot"), productApi("/api/product/comparison")])
    .then(([snapshot, compare]) => { setData(snapshot); setComparison(compare); })
    .catch(() => {});
  useEffect(() => { load(); }, []);

  async function fault() {
    setData(await productApi("/api/product/demo/control", { method: "POST", body: JSON.stringify({ action: "fault" }) }));
  }

  async function reset() {
    setData(await productApi("/api/product/demo/control", { method: "POST", body: JSON.stringify({ action: "reset" }) }));
  }

  const attentionCount = data?.notifications?.length || 0;
  return (
    <Shell role="operator" onRefresh={load}>
      <div className="page-heading">
        <div><span className="eyebrow">TỔNG QUAN MẠNG LƯỚI</span><h1>Nội dung cần xử lý</h1><p>Tình trạng vật lý của trạm, các yêu cầu đã xác minh và sự kiện đáng tin cậy.</p></div>
        <div><button className="quiet-button" onClick={reset}>Đặt lại demo</button><button className="secondary-button" onClick={fault} disabled={data?.mode === "fault"} style={{ marginLeft: 8 }}>{data?.mode === "fault" ? "Đã mô phỏng lỗi C-02" : "Mô phỏng lỗi C-02"}</button></div>
      </div>
      <div className="grid">
        <div className="span-8">
          <Section eyebrow="CẦN XỬ LÝ" title={attentionCount + " mục cần xử lý"}>
            <div className="panel attention-list">
              {data?.notifications?.length ? data.notifications.map((notification) => <div className="attention-row" key={notification.id}><div><Status value="DISRUPTED" /> <strong>{notificationMessage(notification)}</strong><small>Thông báo đáng tin cậy · cần người dùng xử lý</small></div><Link className="secondary-button" href="/operator/requests/RQ-1042">Xem yêu cầu</Link></div>) : <div className="muted">Hiện không có sự cố vận hành cần xử lý.</div>}
            </div>
          </Section>
          <Section eyebrow="TÌNH TRẠNG TRẠM" title="Trạng thái mạng lưới">
            <div className="panel data-list">{data?.stations?.map((station) => <Link className="data-row" href={`/operator/stations/${station.id}`} key={station.id}><div><strong>{stationDisplayName(station.name, station.id)}</strong><small>{station.chargers.map((charger) => charger.id + " · " + charger.status).join(" · ")}</small></div><Status value={station.health} /></Link>)}</div>
          </Section>
          <Section eyebrow="SO SÁNH TẮC NGHẼN" title="Cùng một tải công việc xác định">
            <div className="panel"><table className="table"><thead><tr><th>Chính sách</th><th>Thời gian chờ TB</th><th>Chưa phục vụ</th><th>Vi phạm</th></tr></thead><tbody>{comparison?.results?.map((result) => <tr key={result.policy}><td>{result.policy}</td><td>{result.average_wait_minutes} phút</td><td>{result.unserved_rate}</td><td>{result.hard_constraint_violations}</td></tr>)}</tbody></table><p className="muted">Cùng ràng buộc, ngữ nghĩa xác nhận và mẫu số. Dữ liệu mẫu PURE_SYNTHETIC; không khẳng định P-036 luôn tốt hơn.</p></div>
          </Section>
          <Section eyebrow="SỰ KIỆN GẦN ĐÂY" title="Luồng sự kiện đáng tin cậy">
            <div className="panel timeline">{(data?.events || []).slice(0, 5).map((event) => <div className="timeline-row" key={event.id}><time>{event.minute} phút</time><span className="source">{event.source}</span><span>{eventMessage(event)}</span></div>)}</div>
          </Section>
        </div>
        <aside className="span-4"><Section eyebrow="TRỢ LÝ VẬN HÀNH" title="Trợ lý vận hành"><div className="panel"><p className="muted">Hỏi về sự cố, phương án thay thế đã được xác minh hoặc nội dung đang cần xử lý.</p><button className="primary" onClick={async () => { setCopilot(true); setAnswer((await productApi("/api/product/operator/copilot", { method: "POST", body: JSON.stringify({ request_id: "RQ-1042", utterance: "Why was this request disrupted?" }) })).answer); }}>Mở phân tích của trợ lý</button></div></Section></aside>
      </div>
      {copilot && <div className="copilot"><h3>TRỢ LÝ VẬN HÀNH</h3><p className="muted">Dựa trên bằng chứng RUNTIME, VERIFIER và WORKFLOW đáng tin cậy.</p><div className="copilot-answer">{copilotAnswer(answer)}</div><button className="quiet-button" onClick={() => setCopilot(false)} style={{ marginTop: 12 }}>Đóng</button></div>}
    </Shell>
  );
}

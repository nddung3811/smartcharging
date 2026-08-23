"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Shell, Section, Status } from "../../../../components/Shell";
import { eventMessage, stationDisplayName, unavailable } from "../../../../lib/copy";
import { productApi } from "../../../../lib/api";
import { formatClockMinute } from "../../../../lib/time-view-model.mjs";

function display(value) {
  return value === null || value === undefined ? unavailable : value;
}

export default function StationPage() {
  const { stationId } = useParams();
  const [station, setStation] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [stale, setStale] = useState(false);
  const stationRef = useRef(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await productApi("/api/product/snapshot");
      const next = data.stations.find((item) => item.id === stationId) || null;
      stationRef.current = next;
      setStation(next);
      setStale(false);
    } catch (loadError) {
      setStale(Boolean(stationRef.current));
      setError(loadError instanceof Error ? loadError.message : "Không thể tải trạng thái trạm.");
    } finally {
      setLoading(false);
    }
  }, [stationId]);

  useEffect(() => { load(); }, [load]);

  const power = station?.site_power;
  return (
    <Shell role="operator" onRefresh={load} refreshDisabled={loading}>
      <div className="page-heading"><div><span className="eyebrow">CHI TIẾT TRẠM</span><h1>{stationDisplayName(station?.name, stationId)}</h1><p>Ưu tiên sự thật vật lý: tình trạng trạm và trạng thái bộ sạc được hiển thị riêng.</p></div>{station && <Status value={station.health} />}</div>
      {error && <div className="panel error" role="alert">{error} {stale ? "Dữ liệu bên dưới có thể đã cũ." : "Không có snapshot để hiển thị."} <button type="button" className="inline-retry" onClick={load} disabled={loading}>Thử tải lại</button></div>}
      {!station && loading && <div className="panel muted" role="status">Đang tải trạng thái trạm…</div>}
      {!station && !loading && !error && <div className="panel muted">Không tìm thấy trạm trong Product snapshot hiện hành.</div>}
      {station && (
      <div className="grid">
        <div className="span-8">
          <Section eyebrow="TRẠNG THÁI TRẠM" title="Tình trạng vật lý">
            <div className="panel summary-grid"><div className="summary-item"><span className="eyebrow">Trạng thái trạm</span><Status value={station?.health} /></div><div className="summary-item"><span className="eyebrow">Thời điểm hiện tại</span><strong>{formatClockMinute(station?.current_minute) || unavailable}</strong></div></div>
          </Section>
          <Section eyebrow="CÔNG SUẤT TRẠM" title="Công suất trạm">
            <div className="panel power-panel"><div className="power-values"><strong>{display(power?.current_load_kw)} / {display(power?.capacity_kw)} kW</strong><span>Tải hiện hành / công suất canonical</span></div><p className="muted">Nguồn: {display(power?.source)}. Không suy diễn phần trăm utilization ở frontend.</p></div>
          </Section>
          <Section eyebrow="BỘ SẠC" title="Danh sách bộ sạc theo trạng thái hệ thống">
            <div className="panel data-list">{station?.chargers?.length ? station.chargers.map((charger) => <div className="data-row" key={charger.id}><div><strong>{charger.id}</strong><small>{charger.connector} · {display(charger.power_kw)} kW danh định</small>{charger.session && <small>Yêu cầu {charger.session.request_id} · {charger.session.phase || unavailable} · {charger.session.service_status || unavailable}</small>}</div><Status value={charger.status} /></div>) : <div className="muted">Không có dữ liệu bộ sạc.</div>}</div>
          </Section>
        </div>
        <aside className="span-4">
          <Section eyebrow="YÊU CẦU BỊ ẢNH HƯỞNG" title="Công việc hiện tại của trạm">
            <div className="panel data-list">{station?.affected_work?.length ? station.affected_work.map((work) => <div className="data-row" key={work.request_id + "-" + work.charger_id}><div><strong>{work.request_id}</strong><small>{work.charger_id || "Chưa gán bộ sạc"} · {work.phase || unavailable}</small></div><Status value={work.service_status} /></div>) : <div className="muted">Hiện chưa ghi nhận yêu cầu nào bị ảnh hưởng.</div>}</div>
          </Section>
          <Section eyebrow="SỰ KIỆN GẦN ĐÂY CỦA TRẠM" title="Sự kiện đáng tin cậy của trạm">
            <div className="panel timeline">{station?.events?.length ? station.events.map((event) => <div className="timeline-row" key={event.id}><time>{formatClockMinute(event.minute)}</time><span className="source">{({ RUNTIME: "Vận hành", VERIFIER: "Kiểm chứng", WORKFLOW: "Quy trình", AGENT: "Trợ lý" })[event.source] || event.source}</span><span>{eventMessage(event)}</span></div>) : <div className="muted">Hiện chưa có sự kiện của trạm.</div>}</div>
          </Section>
          {station?.affected_work?.[0]?.request_id && <Link className="secondary-button" href={"/operator/requests/" + station.affected_work[0].request_id}>Mở yêu cầu bị ảnh hưởng</Link>}
        </aside>
      </div>
      )}
    </Shell>
  );
}

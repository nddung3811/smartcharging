"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Shell, Section, Status } from "../../../../components/Shell";
import { eventMessage, stationDisplayName, unavailable } from "../../../../lib/copy";
import { productApi } from "../../../../lib/api";

function display(value) {
  return value === null || value === undefined ? unavailable : value;
}

export default function StationPage() {
  const { stationId } = useParams();
  const [station, setStation] = useState(null);

  useEffect(() => {
    productApi("/api/product/snapshot").then((data) => setStation(data.stations.find((item) => item.id === stationId)));
  }, [stationId]);

  const power = station?.site_power;
  const percent = power?.capacity_kw ? Math.min(100, (power.current_load_kw / power.capacity_kw) * 100) : 0;
  return (
    <Shell role="operator">
      <div className="page-heading"><div><span className="eyebrow">CHI TIẾT TRẠM</span><h1>{stationDisplayName(station?.name, stationId)}</h1><p>Ưu tiên sự thật vật lý: tình trạng trạm và trạng thái bộ sạc được hiển thị riêng.</p></div>{station && <Status value={station.health} />}</div>
      <div className="grid">
        <div className="span-8">
          <Section eyebrow="TRẠNG THÁI TRẠM" title="Tình trạng vật lý">
            <div className="panel summary-grid"><div className="summary-item"><span className="eyebrow">Trạng thái trạm</span><Status value={station?.health} /></div><div className="summary-item"><span className="eyebrow">Phút hiện tại</span><strong>{display(station?.current_minute)}</strong></div></div>
          </Section>
          <Section eyebrow="CÔNG SUẤT TRẠM" title="Công suất trạm">
            <div className="panel power-panel"><div className="power-values"><strong>{display(power?.current_load_kw)} kW</strong><span>trên giới hạn {display(power?.capacity_kw)} kW</span></div>{power && <div className="meter-track" aria-label="Tải công suất hiện tại"><span className="meter-fill" style={{ width: percent + "%" }} /></div>}<p className="muted">Nguồn: {display(power?.source)}</p></div>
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
            <div className="panel timeline">{station?.events?.length ? station.events.map((event) => <div className="timeline-row" key={event.id}><time>{event.minute} phút</time><span className="source">{event.source}</span><span>{eventMessage(event)}</span></div>) : <div className="muted">Hiện chưa có sự kiện của trạm.</div>}</div>
          </Section>
          {station?.affected_work?.[0]?.request_id && <Link className="secondary-button" href={"/operator/requests/" + station.affected_work[0].request_id}>Mở yêu cầu bị ảnh hưởng</Link>}
        </aside>
      </div>
    </Shell>
  );
}

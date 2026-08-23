"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Shell, Section, Status } from "../../../components/Shell";
import { powerSourceLabel, stationName, unavailable } from "../../../lib/copy";
import { productApi } from "../../../lib/api";

function value(number) {
  return number === null || number === undefined ? unavailable : number.toLocaleString("vi-VN");
}

export default function StationsPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await productApi("/api/product/snapshot"));
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "Không thể tải danh sách trạm mô phỏng.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const stations = data?.stations || [];
  return (
    <Shell role="operator" onRefresh={load} refreshDisabled={loading}>
      <div className="page-heading">
        <div>
          <span className="eyebrow">MẠNG THỬ NGHIỆM</span>
          <h1>Chọn trạm mô phỏng</h1>
          <p>A, B và C là tài nguyên của kịch bản điều phối, không phải các trạm địa chỉ thật trong luồng tìm kiếm của tài xế.</p>
        </div>
      </div>

      {error && <div className="panel error" role="alert">{error} <button type="button" className="inline-retry" onClick={load} disabled={loading}>Thử tải lại</button></div>}
      {!data && loading && <div className="panel muted" role="status">Đang tải danh sách trạm…</div>}

      <Section eyebrow="TRẠNG THÁI MÔ PHỎNG" title={`${stations.length} trạm trong kịch bản hiện tại`}>
        <div className="panel data-list">
          {stations.map((station) => (
            <div className="data-row" key={station.id}>
              <div>
                <strong><Link href={`/operator/stations/${station.id}`}>{stationName(station.id)}</Link></strong>
                <small>
                  {value(station.site_power?.current_load_kw)} / {value(station.site_power?.capacity_kw)} kW
                  {station.site_power?.source ? ` · ${powerSourceLabel(station.site_power.source)}` : ""}
                  {` · ${station.chargers?.length || 0} bộ sạc`}
                </small>
              </div>
              <Status value={station.health} />
            </div>
          ))}
          {!loading && !stations.length && <div className="muted">Chưa có trạm trong kịch bản hiện tại.</div>}
        </div>
      </Section>

      <div className="panel muted">
        Trạm thật theo tỉnh, quận hoặc địa chỉ hiện chỉ được dùng để tìm phương án cho tài xế. Hệ thống chưa nhận telemetry trực tiếp của các trạm đó, nên không hiển thị tải hoặc trạng thái bộ sạc tại đây.
      </div>
    </Shell>
  );
}

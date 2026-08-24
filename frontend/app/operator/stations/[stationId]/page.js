"use client";

import dynamic from "next/dynamic";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Shell, Section } from "../../../../components/Shell";
import { productApi } from "../../../../lib/api";

const StationCatalogMap = dynamic(() => import("../../../../components/operator/StationCatalogMap"), { ssr: false });

function number(value, unit) {
  return `${Number(value).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} ${unit}`;
}

export default function StationPage() {
  const { stationId } = useParams();
  const router = useRouter();
  const [station, setStation] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setStation(await productApi(`/api/product/v2/stations/${stationId}`));
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "Không thể tải thông tin trạm.");
    } finally {
      setLoading(false);
    }
  }, [stationId]);

  useEffect(() => { load(); }, [load]);

  return (
    <Shell role="operator" onRefresh={load} refreshDisabled={loading}>
      <div className="page-heading">
        <div>
          <span className="eyebrow">CHI TIẾT TRẠM SẠC</span>
          <h1>{station?.name || stationId}</h1>
          <p>{station?.address || station?.commune_name || "Chưa có địa chỉ chi tiết"}</p>
        </div>
        {station && <span className="status status-unresolved"><span className="status-dot" />Chưa có dữ liệu vận hành tức thời</span>}
      </div>
      {error && <div className="panel error" role="alert">{error} <button type="button" className="inline-retry" onClick={load} disabled={loading}>Thử lại</button></div>}
      {!station && loading && <div className="panel muted">Đang tải thông tin trạm…</div>}
      {station && (
        <div className="grid">
          <div className="span-6">
            <Section eyebrow="THÔNG TIN DỮ LIỆU" title="Năng lực và cấu hình mô phỏng">
              <div className="panel summary-grid">
                <div className="summary-item"><span className="eyebrow">Đầu nối dùng để mô phỏng</span><strong>{station.connector_types.join(", ")}</strong></div>
                <div className="summary-item"><span className="eyebrow">Công suất bộ sạc</span><strong>{number(station.charger_power_kw, "kW")}</strong></div>
                <div className="summary-item"><span className="eyebrow">Số cổng</span><strong>{station.charger_count.toLocaleString("vi-VN")}</strong></div>
                <div className="summary-item"><span className="eyebrow">Công suất trạm</span><strong>{number(station.site_power_kw, "kW")}</strong></div>
              </div>
            </Section>
            <Section eyebrow="NGUỒN DỮ LIỆU" title="Phạm vi có thể khẳng định">
              <div className="panel data-list">
                <div className="data-row"><div><strong>Phiên bản dữ liệu</strong><small>Dùng cùng một bản dữ liệu trong lần đánh giá hiện tại.</small><details><summary>Xem chi tiết kỹ thuật</summary><code>{station.snapshot_version}</code></details></div></div>
                <div className="data-row"><div><strong>Nguồn vị trí và cấu hình</strong><small>Vị trí lấy từ danh mục đã nhập; cấu hình sạc đang dùng cho mô phỏng.</small><details><summary>Xem chi tiết kỹ thuật</summary><code>{station.provenance}</code></details></div></div>
                <div className="data-row"><div><strong>Vận hành hiện tại</strong><small>Chưa kết nối dữ liệu vận hành tức thời, không suy diễn rảnh/bận hoặc tình trạng bộ sạc.</small></div></div>
              </div>
            </Section>
          </div>
          <div className="span-6">
            <Section eyebrow="VỊ TRÍ" title="Bản đồ trạm">
              <div className="panel station-map-panel">
                <StationCatalogMap stations={[station]} selectedStationId={station.station_id} />
              </div>
            </Section>
            <button className="secondary-button" type="button" onClick={() => router.push("/operator/stations")}>Quay lại danh sách</button>
          </div>
        </div>
      )}
    </Shell>
  );
}

"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Shell, Section } from "../../../components/Shell";
import { productApi } from "../../../lib/api";

const StationCatalogMap = dynamic(() => import("../../../components/operator/StationCatalogMap"), {
  ssr: false,
  loading: () => <div className="station-map-empty">Đang tải bản đồ…</div>,
});

function power(value) {
  return `${Number(value).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} kW`;
}

export default function StationsPage() {
  const [data, setData] = useState({ stations: [], total: 0, page: 1, page_size: 30 });
  const [query, setQuery] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedStationId, setSelectedStationId] = useState(null);

  const load = useCallback(async (page = 1, search = "") => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ page: String(page), page_size: "30" });
      if (search) params.set("q", search);
      const payload = await productApi(`/api/product/v2/stations?${params}`);
      setData(payload);
      setSelectedStationId(payload.stations?.[0]?.station_id || null);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "Không thể tải danh mục trạm sạc.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(1, ""); }, [load]);

  function search(event) {
    event.preventDefault();
    const normalized = query.trim();
    setAppliedQuery(normalized);
    load(1, normalized);
  }

  const totalPages = Math.max(1, Math.ceil(data.total / data.page_size));
  return (
    <Shell role="operator" onRefresh={() => load(data.page, appliedQuery)} refreshDisabled={loading}>
      <div className="page-heading">
        <div>
          <span className="eyebrow">DANH MỤC TRẠM SẠC</span>
          <h1>Trạm sạc theo địa chỉ thực</h1>
          <p>{data.total.toLocaleString("vi-VN")} trạm trong bản dữ liệu hiện hành · trạng thái trực tuyến chỉ hiện khi có dữ liệu vận hành tức thời.</p>
        </div>
      </div>

      <form className="panel station-search" onSubmit={search}>
        <label htmlFor="station-search">Tìm theo tên, địa chỉ hoặc phường/xã</label>
        <div>
          <input id="station-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Ví dụ: Bà Triệu, Hoàng Mai…" />
          <button className="primary" type="submit" disabled={loading}>Tìm trạm</button>
        </div>
      </form>

      {error && <div className="panel error" role="alert">{error} <button type="button" className="inline-retry" onClick={() => load(data.page, appliedQuery)} disabled={loading}>Thử lại</button></div>}
      <div className="station-catalog-layout">
        <Section eyebrow="KẾT QUẢ" title={`Trang ${data.page}/${totalPages}`}>
          <div className="panel station-result-list">
            {data.stations.map((station) => (
              <article className={station.station_id === selectedStationId ? "station-result selected" : "station-result"} key={station.station_id}>
                <button type="button" onClick={() => setSelectedStationId(station.station_id)}>
                  <strong>{station.name}</strong>
                  <span>{station.address || station.commune_name || "Chưa có địa chỉ chi tiết"}</span>
                  <small>{station.connector_types.join(", ")} · {power(station.charger_power_kw)} · {station.charger_count} cổng</small>
                  <em>Chưa có dữ liệu trực tuyến</em>
                </button>
                <Link href={`/operator/stations/${station.station_id}`}>Xem chi tiết</Link>
              </article>
            ))}
            {!loading && !data.stations.length && <div className="muted">Không tìm thấy trạm phù hợp.</div>}
          </div>
          <div className="station-pagination">
            <button type="button" onClick={() => load(data.page - 1, appliedQuery)} disabled={loading || data.page <= 1}>Trang trước</button>
            <span>{data.total.toLocaleString("vi-VN")} kết quả</span>
            <button type="button" onClick={() => load(data.page + 1, appliedQuery)} disabled={loading || data.page >= totalPages}>Trang sau</button>
          </div>
        </Section>
        <Section eyebrow="BẢN ĐỒ" title="Vị trí trong trang kết quả">
          <div className="panel station-map-panel">
            <StationCatalogMap stations={data.stations} selectedStationId={selectedStationId} onSelect={setSelectedStationId} />
            <small>Bản đồ chỉ hiển thị các trạm trong trang kết quả hiện tại để luôn phản hồi nhanh.</small>
          </div>
        </Section>
      </div>
      <div className="panel muted station-truth-note">
        Danh mục này xác minh vị trí và năng lực thiết kế từ bản dữ liệu hiện hành. “Chưa có dữ liệu trực tuyến” không có nghĩa là trạm hỏng hoặc đang rảnh.
      </div>
    </Shell>
  );
}

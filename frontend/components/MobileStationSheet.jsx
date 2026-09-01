const AMENITY_LABELS = {
  wifi: "Wi-Fi",
  restroom: "Nhà vệ sinh",
  coffee: "Cà phê",
  shopping: "Mua sắm",
};

function displayNumber(value, suffix = "") {
  if (value == null) return "Chưa có dữ liệu";
  return `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 }).format(value)}${suffix}`;
}

export function MobileStationSheet({ stations, summary, expanded, selectedId, recommendedIds = [], recommendationMode = false, onToggle, onSelect, onNavigate }) {
  const recommended = new Set(recommendedIds.map(String));
  return (
    <section className={`mobile-station-sheet${expanded ? " expanded" : ""}`} aria-label="Các trạm sạc gần bạn">
      <button
        type="button"
        className="mobile-sheet-handle"
        aria-label={expanded ? "Thu gọn danh sách trạm" : "Mở rộng danh sách trạm"}
        aria-expanded={expanded}
        onClick={onToggle}
      >
        <span aria-hidden="true" />
      </button>
      <button type="button" className="mobile-station-summary" onClick={onToggle} aria-expanded={expanded}>
        <span className={`mobile-summary-total${recommendationMode ? " recommended" : ""}`}><strong>{summary.total}</strong><small>{recommendationMode ? "Trạm đề xuất" : "Trạm gần bạn"}</small></span>
        <span className="mobile-summary-stat available"><strong>{summary.available}</strong><small>Còn trống</small></span>
        <span className="mobile-summary-stat busy"><strong>{summary.busy}</strong><small>Đang bận</small></span>
        <span className="mobile-summary-stat full"><strong>{summary.full}</strong><small>Hết chỗ</small></span>
      </button>
      {expanded && <div className="mobile-station-card-list">
        {stations.length === 0 ? (
          <div className="mobile-station-empty" role="status">
            <strong>Không tìm thấy trạm phù hợp</strong>
            <span>Thử chọn “Tất cả” hoặc di chuyển bản đồ sang khu vực khác.</span>
          </div>
        ) : stations.map((station) => {
          const isRecommended = recommended.has(String(station.id));
          return (
          <article key={station.id} className={`mobile-station-card${String(station.id) === String(selectedId) ? " selected" : ""}${isRecommended ? " recommended" : ""}`}>
            <button type="button" className="mobile-station-card-main" onClick={() => onSelect(station)}>
              <span className={`mobile-station-type ${station.chargerType?.toLowerCase() || "unknown"}`} aria-hidden="true">{station.chargerType || "EV"}</span>
              <span className="mobile-station-card-copy">
                {isRecommended && <span className="mobile-recommendation-badge">Trợ lý đề xuất</span>}
                <span className="mobile-station-card-topline">
                  <span className="mobile-distance">{displayNumber(station.distanceKm, " km")}</span>
                  {station.rating != null && <span className="mobile-rating" aria-label={`Đánh giá ${station.rating} trên 5`}>★ {station.rating}</span>}
                </span>
                <strong>{station.name}</strong>
                <span className={`mobile-ports status-${station.mobileStatus.toLowerCase()}`}>
                  {station.totalPorts == null
                    ? "Chưa có dữ liệu cổng"
                    : station.availablePorts == null
                      ? `${station.totalPorts} cổng · chưa có dữ liệu trống`
                      : `${station.availablePorts}/${station.totalPorts} cổng trống`}
                  {station.chargerType && <> <i>•</i> {station.chargerType} {station.maxPowerKw > 0 ? displayNumber(station.maxPowerKw, " kW") : ""}</>}
                </span>
                {station.amenities?.length > 0 && (
                  <span className="mobile-amenities" aria-label={`Tiện ích: ${station.amenities.map((item) => AMENITY_LABELS[item] || item).join(", ")}`}>
                    {station.amenities.map((item) => <i key={item} title={AMENITY_LABELS[item] || item}>{item === "wifi" ? "⌁" : item === "restroom" ? "♙" : item === "coffee" ? "♨" : "⌂"}</i>)}
                  </span>
                )}
              </span>
            </button>
            <button type="button" className="mobile-navigation-button" aria-label={`Chỉ đường đến ${station.name}`} onClick={() => onNavigate(station)}>
              <span className="mobile-station-icon icon-navigation" aria-hidden="true" />
            </button>
          </article>
          );
        })}
      </div>}
    </section>
  );
}

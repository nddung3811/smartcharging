const FILTERS = [
  { id: "all", label: "Tất cả", icon: "grid" },
  { id: "dc", label: "DC nhanh", icon: "bolt" },
  { id: "ac", label: "AC thường", icon: "charger" },
  { id: "available", label: "Còn trống", icon: "available" },
];

export function MobileStationMapControls({ query, activeFilter, searching, onQueryChange, onSearch, onFilterChange }) {
  return (
    <section className="mobile-station-controls" aria-label="Tìm và lọc trạm sạc">
      <form className="mobile-station-search-row" onSubmit={onSearch}>
        <label className="mobile-station-search">
          <span className="mobile-station-icon icon-search" aria-hidden="true" />
          <span className="sr-only">Tìm vị trí hoặc trạm sạc</span>
          <input
            type="search"
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            placeholder="Tìm vị trí, trạm sạc..."
            autoComplete="off"
          />
        </label>
        <button className="mobile-filter-button" type="button" aria-label="Chọn bộ lọc trạm" onClick={() => onFilterChange(activeFilter === "all" ? "available" : "all")}>
          <span className="mobile-station-icon icon-filter" aria-hidden="true" />
          <span>Bộ lọc</span>
        </button>
        <button className="sr-only" type="submit">{searching ? "Đang tìm" : "Tìm kiếm"}</button>
      </form>
      <div className="mobile-filter-chips" role="group" aria-label="Lọc theo loại trạm">
        {FILTERS.map((filter) => (
          <button
            key={filter.id}
            type="button"
            className={`mobile-filter-chip${activeFilter === filter.id ? " active" : ""}`}
            aria-pressed={activeFilter === filter.id}
            onClick={() => onFilterChange(filter.id)}
          >
            <span className={`mobile-filter-chip-icon icon-${filter.icon}`} aria-hidden="true" />
            {filter.label}
          </button>
        ))}
      </div>
    </section>
  );
}

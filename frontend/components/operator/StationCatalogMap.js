"use client";

import L from "leaflet";
import { useEffect, useRef, useState } from "react";

function validPoint(station) {
  return Number.isFinite(station?.latitude) && Number.isFinite(station?.longitude);
}

function popup(station, onSelect) {
  const content = document.createElement("div");
  content.className = "station-map-popup";
  const title = document.createElement("strong");
  title.textContent = station.name;
  const address = document.createElement("span");
  address.textContent = station.address || station.commune_name || "Chưa có địa chỉ chi tiết";
  const status = document.createElement("small");
  status.textContent = "Chưa có dữ liệu vận hành tức thời";
  content.append(title, address, status);
  if (onSelect) {
    const action = document.createElement("button");
    action.type = "button";
    action.textContent = "Xem chi tiết";
    action.addEventListener("click", () => onSelect(station.station_id));
    content.append(action);
  }
  return content;
}

export default function StationCatalogMap({ stations, selectedStationId, onSelect }) {
  const mapElement = useRef(null);
  const [tileUnavailable, setTileUnavailable] = useState(false);

  useEffect(() => {
    const points = stations.filter(validPoint);
    if (!mapElement.current || !points.length) return undefined;
    const map = L.map(mapElement.current, { scrollWheelZoom: false, zoomControl: false });
    map.attributionControl.setPrefix(false);
    L.control.zoom({ zoomInTitle: "Phóng to", zoomOutTitle: "Thu nhỏ" }).addTo(map);
    const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
    });
    tiles.on("tileload", () => setTileUnavailable(false));
    tiles.on("tileerror", () => setTileUnavailable(true));
    tiles.addTo(map);
    const bounds = [];
    points.forEach((station) => {
      const selected = station.station_id === selectedStationId;
      bounds.push([station.latitude, station.longitude]);
      const marker = L.circleMarker([station.latitude, station.longitude], {
        radius: selected ? 10 : 7,
        color: "#ffffff",
        weight: 3,
        fillColor: selected ? "#172033" : "#62b51f",
        fillOpacity: 1,
      });
      if (onSelect) marker.on("click", () => onSelect(station.station_id));
      marker.bindTooltip(station.name, { direction: "top", permanent: selected });
      marker.bindPopup(popup(station, onSelect));
      marker.addTo(map);
    });
    if (bounds.length === 1) map.setView(bounds[0], 14, { animate: false });
    else map.fitBounds(bounds, { padding: [32, 32], maxZoom: 14, animate: false });
    return () => map.remove();
  }, [onSelect, selectedStationId, stations]);

  if (!stations.some(validPoint)) return <div className="station-map-empty">Không có tọa độ trong trang kết quả này.</div>;
  return (
    <div className="station-map-frame">
      <div ref={mapElement} className="station-catalog-map" aria-label="Bản đồ các trạm sạc trong trang kết quả" />
      {tileUnavailable && <span className="station-map-warning">Không tải được nền OSM · điểm đánh dấu vẫn giữ đúng tọa độ</span>}
    </div>
  );
}

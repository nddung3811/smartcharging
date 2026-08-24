"use client";

import L from "leaflet";
import { useEffect, useRef, useState } from "react";
import { formatDriverNumber, stationName } from "../../lib/driver-view-model.mjs";
import styles from "./DriverCore.module.css";

function validPoint(item) {
  return Number.isFinite(item?.latitude) && Number.isFinite(item?.longitude);
}

function popupContent(candidate, label, onSelectStation) {
  const content = document.createElement("div");
  content.className = styles.mapPopup;

  const title = document.createElement("strong");
  title.textContent = label;
  content.append(title);

  if (candidate.address) {
    const address = document.createElement("span");
    address.textContent = candidate.address;
    content.append(address);
  }

  const facts = document.createElement("small");
  facts.textContent = [
    formatDriverNumber(candidate.road_distance_km, "km"),
    formatDriverNumber(candidate.travel_time_min, "phút", 0),
  ].filter(Boolean).join(" · ");
  if (facts.textContent) content.append(facts);

  const action = document.createElement("button");
  action.type = "button";
  action.textContent = "Xem trạm này";
  action.addEventListener("click", () => onSelectStation(candidate.station_id));
  content.append(action);
  return content;
}

export default function DriverMap({ driver, candidates, selectedStationId, onSelectStation }) {
  const mapElementRef = useRef(null);
  const [tileUnavailable, setTileUnavailable] = useState(false);

  useEffect(() => {
    const element = mapElementRef.current;
    const stations = candidates.filter(validPoint);
    if (!element || !validPoint(driver) || !stations.length) return undefined;

    const map = L.map(element, { scrollWheelZoom: false, zoomControl: false, attributionControl: true });
    map.attributionControl.setPrefix(false);
    L.control.zoom({ zoomInTitle: "Phóng to", zoomOutTitle: "Thu nhỏ" }).addTo(map);
    const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
    });
    tiles.on("tileload", () => setTileUnavailable(false));
    tiles.on("tileerror", () => setTileUnavailable(true));
    tiles.addTo(map);

    const points = [[driver.latitude, driver.longitude]];
    L.circleMarker([driver.latitude, driver.longitude], {
      className: styles.mapDriver,
      radius: 9,
      color: "#ffffff",
      weight: 3,
      fillColor: "#172033",
      fillOpacity: 1,
    }).bindTooltip("Bạn đang ở đây", { direction: "top", permanent: true, offset: [0, -8] }).addTo(map);

    stations.forEach((candidate) => {
      const selected = candidate.station_id === selectedStationId;
      const label = candidate.name || stationName(candidate.station_id);
      points.push([candidate.latitude, candidate.longitude]);
      const marker = L.circleMarker([candidate.latitude, candidate.longitude], {
        className: selected ? styles.mapStationSelected : styles.mapStation,
        radius: selected ? 11 : 8,
        color: "#ffffff",
        weight: 3,
        fillColor: selected ? "#172033" : "#62b51f",
        fillOpacity: 1,
      });
      marker.on("click", () => onSelectStation(candidate.station_id));
      marker.bindTooltip(label, { direction: "top", permanent: selected, offset: [0, -8] });
      marker.bindPopup(popupContent(candidate, label, onSelectStation));
      marker.addTo(map);
    });

    map.fitBounds(points, { padding: [34, 34], maxZoom: 15, animate: false });
    return () => map.remove();
  }, [candidates, driver, onSelectStation, selectedStationId]);

  if (!validPoint(driver) || !candidates.some(validPoint)) return <div className={styles.mapLoading}>Chưa có đủ tọa độ để hiển thị bản đồ.</div>;
  return (
    <div className={styles.mapFrame}>
      <div ref={mapElementRef} className={styles.realMap} role="group" aria-label="Bản đồ OpenStreetMap hiển thị vị trí hiện tại và các trạm sạc" />
      {tileUnavailable && <span className={styles.mapFallbackNotice}>Không tải được nền OSM · các điểm đánh dấu vẫn đúng tọa độ</span>}
    </div>
  );
}

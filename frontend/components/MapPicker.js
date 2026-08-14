"use client";

import { useEffect, useRef, useState } from "react";
import mapboxgl from "mapbox-gl";
import { validCoordinate } from "@/lib/map";

const DEFAULT_CENTER = [105.804817, 21.028511];

export function MapPicker({
  latitude,
  longitude,
  onChange,
  onStationSelect,
  stations = [],
  editable = true,
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const initialCoordinateRef = useRef(validCoordinate(latitude, longitude));
  const initialCenterRef = useRef(
    initialCoordinateRef.current
      ? [initialCoordinateRef.current.lon, initialCoordinateRef.current.lat]
      : DEFAULT_CENTER,
  );
  const onChangeRef = useRef(onChange);
  const onStationSelectRef = useRef(onStationSelect);
  const editableRef = useRef(editable);
  const selectedMarkerRef = useRef(null);
  const stationMarkersRef = useRef([]);
  const [error, setError] = useState("");

  useEffect(() => {
    onChangeRef.current = onChange;
    onStationSelectRef.current = onStationSelect;
    editableRef.current = editable;
  }, [editable, onChange, onStationSelect]);

  useEffect(() => {
    const token = process.env.NEXT_PUBLIC_MAPBOX_ACCESS_TOKEN;
    if (!token) {
      setError("Thiếu public Mapbox access token khi build frontend.");
      return undefined;
    }
    if (!containerRef.current || mapRef.current) return undefined;

    const map = new mapboxgl.Map({
      accessToken: token,
      container: containerRef.current,
      style: "mapbox://styles/mapbox/streets-v12",
      center: initialCenterRef.current,
      zoom: 13,
      attributionControl: true,
    });
    map.addControl(new mapboxgl.NavigationControl(), "top-right");
    map.on("click", ({ lngLat }) => {
      if (!editableRef.current) return;
      const point = { lat: lngLat.lat, lon: lngLat.lng };
      onChangeRef.current?.(point);
    });
    map.on("error", () => {
      setError("Không thể tải dữ liệu bản đồ Mapbox. Hãy kiểm tra token và mạng.");
    });
    map.on("load", () => {
      setError("");
      map.resize();
    });
    const resizeObserver = new ResizeObserver(() => map.resize());
    resizeObserver.observe(containerRef.current);
    mapRef.current = map;

    return () => {
      resizeObserver.disconnect();
      stationMarkersRef.current.forEach((marker) => marker.remove());
      selectedMarkerRef.current?.remove();
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    stationMarkersRef.current.forEach((marker) => marker.remove());
    stationMarkersRef.current = stations.map((station) => {
      const element = document.createElement("button");
      element.type = "button";
      element.className = "mapbox-station-marker";
      element.title = station.name;
      element.setAttribute("aria-label", station.name);
      element.addEventListener("click", (event) => {
        event.stopPropagation();
        onStationSelectRef.current?.(station);
      });
      return new mapboxgl.Marker({ element, anchor: "center" })
        .setLngLat([Number(station.longitude), Number(station.latitude)])
        .setPopup(
          new mapboxgl.Popup({ offset: 16 }).setText(
            `${station.name}${station.address ? ` — ${station.address}` : ""}`,
          ),
        )
        .addTo(map);
    });
    if (!validCoordinate(latitude, longitude) && stations.length) {
      const bounds = new mapboxgl.LngLatBounds();
      stations.forEach((station) => {
        const lat = Number(station.latitude);
        const lon = Number(station.longitude);
        if (Number.isFinite(lat) && Number.isFinite(lon)) bounds.extend([lon, lat]);
      });
      if (!bounds.isEmpty()) map.fitBounds(bounds, { padding: 55, maxZoom: 14, duration: 0 });
    }
  }, [stations, latitude, longitude]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const coordinate = validCoordinate(latitude, longitude);
    if (!coordinate) {
      selectedMarkerRef.current?.remove();
      selectedMarkerRef.current = null;
      return;
    }
    const { lat, lon } = coordinate;
    if (!selectedMarkerRef.current) {
      selectedMarkerRef.current = new mapboxgl.Marker({ color: "#c8f55a" })
        .setLngLat([lon, lat])
        .addTo(map);
    } else {
      selectedMarkerRef.current.setLngLat([lon, lat]);
    }
    map.easeTo({ center: [lon, lat], duration: 350 });
  }, [latitude, longitude]);

  function locate() {
    if (!navigator.geolocation) {
      setError("Trình duyệt không hỗ trợ định vị.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setError("");
        onChangeRef.current?.({ lat: coords.latitude, lon: coords.longitude });
      },
      (locationError) => setError(locationError.message),
      { enableHighAccuracy: true, maximumAge: 30_000, timeout: 10_000 },
    );
  }

  return (
    <div className="map-shell">
      {editable && (
        <div className="map-toolbar">
          <button type="button" className="button button-secondary" onClick={locate}>
            ⌖ Vị trí hiện tại
          </button>
          <small>Nhấp bản đồ Mapbox để đặt chính xác vị trí trạm</small>
        </div>
      )}
      {error && <div className="alert alert-error">{error}</div>}
      <div
        ref={containerRef}
        className={`mapbox-map${editable ? "" : " mapbox-map-readonly"}`}
        role="application"
        aria-label={editable ? "Bản đồ Mapbox chọn vị trí" : "Bản đồ Mapbox các trạm sạc"}
      />
    </div>
  );
}

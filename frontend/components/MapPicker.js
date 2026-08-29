"use client";

import { useEffect, useRef, useState } from "react";
import mapboxgl from "mapbox-gl";
import { validCoordinate } from "@/lib/map";
import {
  clusterCountVisibility,
  stationFeatureCollection,
  viewportBounds,
} from "@/lib/station-discovery";

// Neutral Vietnam overview until the browser returns a real position.
const DEFAULT_CENTER = [108.2772, 14.0583];
const CURRENT_LOCATION_RADIUS_KM = 2;
const STATION_SOURCE = "station-discovery";
const STATION_CLUSTERS = "station-discovery-clusters";
const STATION_CLUSTER_COUNT = "station-discovery-cluster-count";
const STATION_POINTS = "station-discovery-points";
const MAP_LOAD_TIMEOUT_MS = 5_000;

function fitCurrentLocation(map, latitude, longitude) {
  const latitudeDelta = CURRENT_LOCATION_RADIUS_KM / 110.574;
  const longitudeScale = Math.max(Math.cos((latitude * Math.PI) / 180), 0.01);
  const longitudeDelta = CURRENT_LOCATION_RADIUS_KM / (111.32 * longitudeScale);
  map.fitBounds(
    [
      [longitude - longitudeDelta, latitude - latitudeDelta],
      [longitude + longitudeDelta, latitude + latitudeDelta],
    ],
    { padding: 48, duration: 500 },
  );
}

export function MapPicker({
  latitude,
  longitude,
  onChange,
  onStationSelect,
  stations = [],
  editable = true,
  selectedStationId = null,
  highlightedStationIds = [],
  routeOrigin = null,
  routeDestination = null,
  showLocate = false,
  onViewportChange,
  isTruncated = false,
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
  const onViewportChangeRef = useRef(onViewportChange);
  const editableRef = useRef(editable);
  const currentLocationMarkerRef = useRef(null);
  const selectedStationMarkerRef = useRef(null);
  const stationsByIdRef = useRef(new Map());
  const viewportIntentRef = useRef("automatic");
  const [error, setError] = useState("");
  const [mapReady, setMapReady] = useState(false);
  const highlightedKey = highlightedStationIds.join(",");
  const previousFocusRef = useRef({ highlightedKey, selectedStationId });

  useEffect(() => {
    onChangeRef.current = onChange;
    onStationSelectRef.current = onStationSelect;
    onViewportChangeRef.current = onViewportChange;
    editableRef.current = editable;
  }, [editable, onChange, onStationSelect, onViewportChange]);

  useEffect(() => {
    stationsByIdRef.current = new Map(stations.map((station) => [String(station.id), station]));
  }, [stations]);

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
      zoom: initialCoordinateRef.current ? 13 : 5.2,
      attributionControl: true,
    });
    const loadTimeout = window.setTimeout(() => {
      setError("Không thể tải dữ liệu bản đồ Mapbox. Hãy kiểm tra token và mạng.");
    }, MAP_LOAD_TIMEOUT_MS);
    map.addControl(new mapboxgl.NavigationControl(), "top-right");
    map.on("click", ({ lngLat, point }) => {
      if (!editableRef.current) return;
      if (map.getLayer(STATION_POINTS) && map.queryRenderedFeatures(point, { layers: [STATION_POINTS] }).length) return;
      const clickedPoint = { lat: lngLat.lat, lon: lngLat.lng };
      onChangeRef.current?.(clickedPoint);
    });
    map.on("error", () => {
      setError("Không thể tải dữ liệu bản đồ Mapbox. Hãy kiểm tra token và mạng.");
    });
    map.on("load", () => {
      window.clearTimeout(loadTimeout);
      setError("");
      map.addSource(STATION_SOURCE, {
        type: "geojson",
        data: stationFeatureCollection([]),
        cluster: true,
        clusterMaxZoom: 14,
        clusterRadius: 50,
      });
      map.addLayer({
        id: STATION_CLUSTERS,
        type: "circle",
        source: STATION_SOURCE,
        filter: ["has", "point_count"],
        paint: {
          "circle-color": ["step", ["get", "point_count"], "#2563eb", 50, "#1d4ed8", 150, "#1e3a8a"],
          "circle-radius": ["step", ["get", "point_count"], 18, 50, 24, 150, 30],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2,
        },
      });
      map.addLayer({
        id: STATION_CLUSTER_COUNT,
        type: "symbol",
        source: STATION_SOURCE,
        filter: ["has", "point_count"],
        layout: { "text-field": ["get", "point_count_abbreviated"], "text-size": 12 },
        paint: { "text-color": "#ffffff" },
      });
      map.addLayer({
        id: STATION_POINTS,
        type: "circle",
        source: STATION_SOURCE,
        filter: ["!", ["has", "point_count"]],
        paint: {
          "circle-color": ["case", ["boolean", ["get", "highlighted"], false], "#c8f55a", "#2563eb"],
          "circle-radius": ["case", ["boolean", ["get", "selected"], false], 10, 7],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2,
        },
      });
      map.on("click", STATION_CLUSTERS, (event) => {
        const feature = event.features?.[0];
        const clusterId = feature?.properties?.cluster_id;
        if (clusterId === undefined) return;
        map.getSource(STATION_SOURCE).getClusterExpansionZoom(clusterId, (clusterError, zoom) => {
          if (!clusterError) map.easeTo({ center: feature.geometry.coordinates, zoom });
        });
      });
      map.on("click", STATION_POINTS, (event) => {
        const station = stationsByIdRef.current.get(String(event.features?.[0]?.properties?.id));
        if (!station) return;
        viewportIntentRef.current = "station";
        onStationSelectRef.current?.(station);
      });
      [STATION_CLUSTERS, STATION_POINTS].forEach((layer) => {
        map.on("mouseenter", layer, () => { map.getCanvas().style.cursor = "pointer"; });
        map.on("mouseleave", layer, () => { map.getCanvas().style.cursor = ""; });
      });
      setMapReady(true);
      map.resize();
      onViewportChangeRef.current?.(viewportBounds(map.getBounds()));
    });
    map.on("moveend", () => {
      onViewportChangeRef.current?.(viewportBounds(map.getBounds()));
    });
    const resizeObserver = new ResizeObserver(() => map.resize());
    resizeObserver.observe(containerRef.current);
    mapRef.current = map;

    return () => {
      window.clearTimeout(loadTimeout);
      resizeObserver.disconnect();
      currentLocationMarkerRef.current?.remove();
      selectedStationMarkerRef.current?.remove();
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !map.getLayer(STATION_CLUSTER_COUNT)) return;
    map.setLayoutProperty(
      STATION_CLUSTER_COUNT,
      "visibility",
      clusterCountVisibility(isTruncated),
    );
  }, [isTruncated, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const highlighted = new Set(highlightedKey ? highlightedKey.split(",") : []);
    const focused = new Set(highlighted);
    if (selectedStationId) focused.add(String(selectedStationId));
    map.getSource(STATION_SOURCE)?.setData(stationFeatureCollection(stations, {
      selectedId: selectedStationId,
      highlightedIds: [...highlighted],
    }));
    selectedStationMarkerRef.current?.remove();
    selectedStationMarkerRef.current = null;
    const selectedStation = stations.find((station) => String(station.id) === String(selectedStationId));
    if (selectedStation) {
      selectedStationMarkerRef.current = new mapboxgl.Marker({ color: "#c8f55a" })
        .setLngLat([Number(selectedStation.longitude), Number(selectedStation.latitude)])
        .addTo(map);
      selectedStationMarkerRef.current.getElement().classList.add("mapbox-selected-station-marker");
    }
    const focusChanged = previousFocusRef.current.highlightedKey !== highlightedKey
      || String(previousFocusRef.current.selectedStationId || "") !== String(selectedStationId || "");
    previousFocusRef.current = { highlightedKey, selectedStationId };
    if (focusChanged) viewportIntentRef.current = "station";
    if (focusChanged && focused.size && viewportIntentRef.current !== "location") {
      const bounds = new mapboxgl.LngLatBounds();
      const userCoordinate = validCoordinate(latitude, longitude);
      if (userCoordinate) bounds.extend([userCoordinate.lon, userCoordinate.lat]);
      stations
        .filter((station) => focused.has(String(station.id)))
        .forEach((station) => {
          const lat = Number(station.latitude);
          const lon = Number(station.longitude);
          if (Number.isFinite(lat) && Number.isFinite(lon)) bounds.extend([lon, lat]);
        });
      if (!bounds.isEmpty()) {
        const mobile = containerRef.current?.clientWidth < 620;
        map.fitBounds(bounds, {
          padding: mobile
            ? { top: 80, right: 35, bottom: 260, left: 35 }
            : { top: 80, right: 430, bottom: 80, left: 80 },
          maxZoom: 14,
          duration: 550,
        });
      }
    }
  }, [stations, latitude, longitude, highlightedKey, selectedStationId, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const coordinate = validCoordinate(latitude, longitude);
    if (!coordinate) {
      currentLocationMarkerRef.current?.remove();
      currentLocationMarkerRef.current = null;
      return;
    }
    const { lat, lon } = coordinate;
    if (!currentLocationMarkerRef.current) {
      currentLocationMarkerRef.current = new mapboxgl.Marker({ color: "#c8f55a" })
        .setLngLat([lon, lat])
        .addTo(map);
      currentLocationMarkerRef.current.getElement().classList.add("mapbox-current-location-marker");
    } else {
      currentLocationMarkerRef.current.setLngLat([lon, lat]);
    }
  }, [latitude, longitude, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    const origin = validCoordinate(routeOrigin?.latitude, routeOrigin?.longitude);
    const destination = validCoordinate(routeDestination?.latitude, routeDestination?.longitude);
    if (!map) return undefined;
    let cancelled = false;
    let controller;
    const clearRoute = () => {
      if (map.getLayer("resident-route")) map.removeLayer("resident-route");
      if (map.getSource("resident-route")) map.removeSource("resident-route");
    };
    const drawRoute = async () => {
      if (!map.isStyleLoaded()) return;
      clearRoute();
      if (!origin || !destination) return;
      const token = process.env.NEXT_PUBLIC_MAPBOX_ACCESS_TOKEN;
      controller = new AbortController();
      try {
        const coordinates = `${origin.lon},${origin.lat};${destination.lon},${destination.lat}`;
        const response = await fetch(`https://api.mapbox.com/directions/v5/mapbox/driving/${coordinates}?geometries=geojson&overview=full&access_token=${encodeURIComponent(token)}`, { signal: controller.signal });
        if (!response.ok) throw new Error("route unavailable");
        const payload = await response.json();
        if (cancelled || !payload.routes?.[0]?.geometry) return;
        map.addSource("resident-route", { type: "geojson", data: { type: "Feature", properties: {}, geometry: payload.routes[0].geometry } });
        map.addLayer({ id: "resident-route", type: "line", source: "resident-route", layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#166534", "line-width": 5, "line-opacity": 0.82 } });
        const bounds = new mapboxgl.LngLatBounds();
        payload.routes[0].geometry.coordinates.forEach((point) => bounds.extend(point));
        if (viewportIntentRef.current !== "location") {
          map.fitBounds(bounds, { padding: 72, maxZoom: 15, duration: 500 });
        }
      } catch (routeError) {
        if (routeError.name !== "AbortError") setError("Chưa thể hiển thị đường đi. Thông tin khoảng cách của hệ thống vẫn được giữ nguyên.");
      }
    };
    if (map.isStyleLoaded()) drawRoute();
    else map.once("load", drawRoute);
    return () => { cancelled = true; controller?.abort(); map.off("load", drawRoute); };
  }, [routeDestination?.latitude, routeDestination?.longitude, routeOrigin?.latitude, routeOrigin?.longitude]);

  function locate() {
    if (!navigator.geolocation) {
      setError("Trình duyệt không hỗ trợ định vị.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setError("");
        viewportIntentRef.current = "location";
        onChangeRef.current?.({ lat: coords.latitude, lon: coords.longitude, accuracy_m: coords.accuracy });
        if (mapRef.current) {
          fitCurrentLocation(mapRef.current, coords.latitude, coords.longitude);
        }
      },
      (locationError) => setError(locationError.message),
      { enableHighAccuracy: true, maximumAge: 30_000, timeout: 10_000 },
    );
  }

  return (
    <div className="map-shell">
      {(editable || showLocate) && (
        <div className="map-toolbar">
          <button type="button" className="button button-secondary" onClick={locate}>
            ⌖ Vị trí hiện tại
          </button>
          <small>{editable ? "Nhấp bản đồ để đặt chính xác vị trí trạm" : "Dùng vị trí của bạn để tìm đường và trạm gần nhất"}</small>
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

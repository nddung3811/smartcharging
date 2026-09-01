"use client";

import { useEffect, useRef, useState } from "react";
import mapboxgl from "mapbox-gl";
import { validCoordinate } from "@/lib/map";
import { clusterCountVisibility, partitionStationFeatures, stationFeatureCollection, viewportBounds } from "@/lib/station-discovery";

// Neutral Vietnam overview until the browser returns a real position.
const DEFAULT_CENTER = [108.2772, 14.0583];
const CURRENT_LOCATION_RADIUS_KM = 2;
const MAP_LOAD_TIMEOUT_MS = 5_000;
const STATION_SOURCE_ID = "resident-stations";
const FOCUSED_STATION_SOURCE_ID = "resident-focused-station";
const CLUSTER_LAYER_ID = "resident-station-clusters";
const CLUSTER_COUNT_LAYER_ID = "resident-station-cluster-count";
const STATION_LAYER_ID = "resident-station-points";
const FOCUSED_RING_LAYER_ID = "resident-focused-station-ring";
const FOCUSED_STATION_LAYER_ID = "resident-focused-station-point";
const RECOMMENDED_GLOW_LAYER_ID = "resident-recommended-station-glow";
const RECOMMENDED_RING_LAYER_ID = "resident-recommended-station-ring";
const RECOMMENDED_LABEL_LAYER_ID = "resident-recommended-station-label";
const ROUTE_SOURCE_ID = "resident-route";
const ROUTE_LAYER_ID = "resident-route";
const EMPTY_FEATURE_COLLECTION = { type: "FeatureCollection", features: [] };
const STATION_MARKER_IMAGES = [
  { id: "station-marker-available", color: "#0AA368" },
  { id: "station-marker-busy", color: "#F59E0B" },
  { id: "station-marker-unavailable", color: "#748092" },
];
const VIETNAM_ISLAND_LABELS = [
  { name: "Hoàng Sa", coordinates: [111.606111, 16.535556] },
  { name: "Trường Sa", coordinates: [111.931944, 8.641667] },
];

function restoredCamera(storageKey) {
  if (!storageKey || typeof window === "undefined") return null;
  try {
    const camera = JSON.parse(sessionStorage.getItem(storageKey) || "null");
    if (!Array.isArray(camera?.center) || camera.center.length !== 2) return null;
    if (!camera.center.every(Number.isFinite) || !Number.isFinite(camera.zoom)) return null;
    return camera;
  } catch {
    return null;
  }
}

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

function stationMarkerImageExpression() {
  return [
    "match",
    ["get", "markerStatus"],
    "AVAILABLE", "station-marker-available",
    "BUSY", "station-marker-busy",
    "station-marker-unavailable",
  ];
}

function createStationMarkerImage(color) {
  const canvas = document.createElement("canvas");
  canvas.width = 64;
  canvas.height = 64;
  const context = canvas.getContext("2d");
  context.beginPath();
  context.arc(32, 32, 25, 0, Math.PI * 2);
  context.fillStyle = color;
  context.fill();
  context.lineWidth = 5;
  context.strokeStyle = "#FFFFFF";
  context.stroke();
  context.beginPath();
  context.moveTo(36, 14);
  context.lineTo(21, 34);
  context.lineTo(30.5, 34);
  context.lineTo(28, 50);
  context.lineTo(44, 29);
  context.lineTo(34.5, 29);
  context.closePath();
  context.fillStyle = "#FFFFFF";
  context.fill();
  return context.getImageData(0, 0, 64, 64);
}

function addStationLayers(map, mobile) {
  STATION_MARKER_IMAGES.forEach((marker) => {
    if (!map.hasImage(marker.id)) map.addImage(marker.id, createStationMarkerImage(marker.color), { pixelRatio: 2 });
  });
  map.addSource(STATION_SOURCE_ID, {
    type: "geojson",
    data: EMPTY_FEATURE_COLLECTION,
    cluster: true,
    clusterMaxZoom: 15,
    clusterRadius: mobile ? 52 : 44,
  });
  map.addSource(FOCUSED_STATION_SOURCE_ID, {
    type: "geojson",
    data: EMPTY_FEATURE_COLLECTION,
  });
  map.addLayer({
    id: CLUSTER_LAYER_ID,
    type: "circle",
    source: STATION_SOURCE_ID,
    filter: ["has", "point_count"],
    paint: {
      "circle-color": "#087A4F",
      "circle-radius": ["step", ["get", "point_count"], 14, 10, 17, 30, 20],
      "circle-stroke-color": "rgba(255,255,255,.94)",
      "circle-stroke-width": 2.5,
      "circle-opacity": 0.94,
    },
  });
  map.addLayer({
    id: CLUSTER_COUNT_LAYER_ID,
    type: "symbol",
    source: STATION_SOURCE_ID,
    filter: ["has", "point_count"],
    layout: {
      "text-field": ["get", "point_count_abbreviated"],
      "text-size": 11,
      "text-allow-overlap": true,
    },
    paint: { "text-color": "#FFFFFF" },
  });
  map.addLayer({
    id: STATION_LAYER_ID,
    type: "symbol",
    source: STATION_SOURCE_ID,
    filter: ["!", ["has", "point_count"]],
    layout: {
      "icon-image": stationMarkerImageExpression(),
      "icon-size": ["interpolate", ["linear"], ["zoom"], 10, 0.66, 16, 0.84],
      "icon-allow-overlap": false,
      "icon-ignore-placement": false,
    },
  });
  map.addLayer({
    id: FOCUSED_RING_LAYER_ID,
    type: "circle",
    source: FOCUSED_STATION_SOURCE_ID,
    paint: {
      "circle-color": "rgba(10,22,48,.16)",
      "circle-radius": 16,
      "circle-stroke-color": "rgba(255,255,255,.98)",
      "circle-stroke-width": 2.5,
      "circle-stroke-opacity": 1,
    },
  });
  map.addLayer({
    id: RECOMMENDED_GLOW_LAYER_ID,
    type: "circle",
    source: FOCUSED_STATION_SOURCE_ID,
    filter: ["==", ["get", "recommended"], true],
    paint: {
      "circle-color": "#7C3AED",
      "circle-radius": 27,
      "circle-opacity": 0.24,
      "circle-blur": 0.35,
    },
  });
  map.addLayer({
    id: RECOMMENDED_RING_LAYER_ID,
    type: "circle",
    source: FOCUSED_STATION_SOURCE_ID,
    filter: ["==", ["get", "recommended"], true],
    paint: {
      "circle-color": "rgba(255,255,255,.18)",
      "circle-radius": 19,
      "circle-stroke-color": "#6D28D9",
      "circle-stroke-width": 5,
    },
  });
  map.addLayer({
    id: FOCUSED_STATION_LAYER_ID,
    type: "symbol",
    source: FOCUSED_STATION_SOURCE_ID,
    layout: {
      "icon-image": stationMarkerImageExpression(),
      "icon-size": ["case", ["get", "recommended"], 1.22, 1],
      "icon-allow-overlap": true,
      "icon-ignore-placement": true,
    },
  });
  map.addLayer({
    id: RECOMMENDED_LABEL_LAYER_ID,
    type: "symbol",
    source: FOCUSED_STATION_SOURCE_ID,
    filter: ["==", ["get", "recommended"], true],
    layout: {
      "text-field": "ĐỀ XUẤT",
      "text-size": 11,
      "text-font": ["DIN Pro Bold", "Arial Unicode MS Bold"],
      "text-offset": [0, 3.2],
      "text-allow-overlap": true,
      "text-ignore-placement": true,
    },
    paint: {
      "text-color": "#FFFFFF",
      "text-halo-color": "#5B21B6",
      "text-halo-width": 7,
      "text-halo-blur": 0.5,
    },
  });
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
  recommendedStationIds = [],
  routeOrigin = null,
  routeDestination = null,
  showLocate = false,
  onViewportChange,
  cameraStorageKey = null,
  cameraTarget = null,
  clusterCountsVisible = true,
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
  const islandLabelMarkersRef = useRef([]);
  const stationsRef = useRef(stations);
  const restoredCameraRef = useRef(restoredCamera(cameraStorageKey));
  const viewportIntentRef = useRef("automatic");
  const routeGenerationRef = useRef(0);
  const [error, setError] = useState("");
  const [mapReady, setMapReady] = useState(false);
  const highlightedKey = highlightedStationIds.join(",");
  const recommendedKey = recommendedStationIds.join(",");
  const previousFocusRef = useRef({ highlightedKey, selectedStationId });
  stationsRef.current = stations;

  useEffect(() => {
    onChangeRef.current = onChange;
    onStationSelectRef.current = onStationSelect;
    onViewportChangeRef.current = onViewportChange;
    editableRef.current = editable;
  }, [editable, onChange, onStationSelect, onViewportChange]);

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
      center: restoredCameraRef.current?.center || initialCenterRef.current,
      zoom: restoredCameraRef.current?.zoom ?? (initialCoordinateRef.current ? 13 : 5.2),
      bearing: restoredCameraRef.current?.bearing || 0,
      pitch: restoredCameraRef.current?.pitch || 0,
      attributionControl: true,
    });
    const loadTimeout = window.setTimeout(() => {
      setError("Không thể tải dữ liệu bản đồ Mapbox. Hãy kiểm tra token và mạng.");
    }, MAP_LOAD_TIMEOUT_MS);
    map.on("click", ({ lngLat, point }) => {
      const stationLayers = [
        CLUSTER_LAYER_ID,
        STATION_LAYER_ID,
        FOCUSED_STATION_LAYER_ID,
        RECOMMENDED_GLOW_LAYER_ID,
        RECOMMENDED_RING_LAYER_ID,
        RECOMMENDED_LABEL_LAYER_ID,
      ]
        .filter((layerId) => map.getLayer(layerId));
      if (stationLayers.length && map.queryRenderedFeatures(point, { layers: stationLayers }).length) return;
      if (!editableRef.current) return;
      const clickedPoint = { lat: lngLat.lat, lon: lngLat.lng };
      onChangeRef.current?.(clickedPoint);
    });
    map.on("error", () => {
      setError("Không thể tải dữ liệu bản đồ Mapbox. Hãy kiểm tra token và mạng.");
    });
    map.on("load", () => {
      window.clearTimeout(loadTimeout);
      setError("");
      const initializeStationLayers = () => {
        addStationLayers(map, containerRef.current?.clientWidth < 620);
        const selectStationFeature = (event) => {
          const stationId = event.features?.[0]?.properties?.id;
          const station = stationsRef.current.find((item) => String(item.id) === String(stationId));
          if (!station) return;
          viewportIntentRef.current = "station";
          onStationSelectRef.current?.(station);
        };
        map.on("click", [
          STATION_LAYER_ID,
          FOCUSED_STATION_LAYER_ID,
          RECOMMENDED_GLOW_LAYER_ID,
          RECOMMENDED_RING_LAYER_ID,
          RECOMMENDED_LABEL_LAYER_ID,
        ], selectStationFeature);
        map.on("click", CLUSTER_LAYER_ID, (event) => {
          const feature = event.features?.[0];
          const clusterId = feature?.properties?.cluster_id;
          const source = map.getSource(STATION_SOURCE_ID);
          if (clusterId == null || !source) return;
          source.getClusterExpansionZoom(clusterId, (clusterError, zoom) => {
            if (clusterError || zoom == null) return;
            if (containerRef.current) containerRef.current.dataset.clusterExpansionZoom = String(zoom);
            map.easeTo({ center: feature.geometry.coordinates, zoom, duration: 450 });
          });
        });
        [
          CLUSTER_LAYER_ID,
          STATION_LAYER_ID,
          FOCUSED_STATION_LAYER_ID,
          RECOMMENDED_GLOW_LAYER_ID,
          RECOMMENDED_RING_LAYER_ID,
          RECOMMENDED_LABEL_LAYER_ID,
        ].forEach((layerId) => {
          map.on("mouseenter", layerId, () => { map.getCanvas().style.cursor = "pointer"; });
          map.on("mouseleave", layerId, () => { map.getCanvas().style.cursor = ""; });
        });
        setMapReady(true);
        map.resize();
        onViewportChangeRef.current?.(viewportBounds(map.getBounds()));
      };
      initializeStationLayers();
    });
    map.on("moveend", () => {
      if (cameraStorageKey) {
        const center = map.getCenter();
        sessionStorage.setItem(cameraStorageKey, JSON.stringify({
          center: [center.lng, center.lat],
          zoom: map.getZoom(),
          bearing: map.getBearing(),
          pitch: map.getPitch(),
        }));
      }
      onViewportChangeRef.current?.(viewportBounds(map.getBounds()));
    });
    islandLabelMarkersRef.current = VIETNAM_ISLAND_LABELS.map((label) => {
      const element = document.createElement("div");
      element.className = "map-island-label";
      element.textContent = label.name;
      return new mapboxgl.Marker({ element, anchor: "center" })
        .setLngLat(label.coordinates)
        .addTo(map);
    });
    const handleVisibility = () => {
      if (document.visibilityState === "visible") map.resize();
    };
    document.addEventListener("visibilitychange", handleVisibility);
    const resizeObserver = new ResizeObserver(() => map.resize());
    resizeObserver.observe(containerRef.current);
    mapRef.current = map;

    return () => {
      window.clearTimeout(loadTimeout);
      resizeObserver.disconnect();
      currentLocationMarkerRef.current?.remove();
      islandLabelMarkersRef.current.forEach((marker) => marker.remove());
      document.removeEventListener("visibilitychange", handleVisibility);
      map.remove();
      mapRef.current = null;
    };
  }, [cameraStorageKey]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const highlighted = new Set(highlightedKey ? highlightedKey.split(",") : []);
    const focused = new Set(highlighted);
    if (selectedStationId) focused.add(String(selectedStationId));
    const collection = stationFeatureCollection(stations, {
      selectedId: selectedStationId,
      highlightedIds: [...highlighted],
      recommendedIds: recommendedKey ? recommendedKey.split(",") : [],
    });
    const { focusedFeatures, clusteredFeatures } = partitionStationFeatures(collection);
    map.getSource(STATION_SOURCE_ID)?.setData({ ...collection, features: clusteredFeatures });
    map.getSource(FOCUSED_STATION_SOURCE_ID)?.setData({ ...collection, features: focusedFeatures });
    if (containerRef.current) {
      containerRef.current.dataset.stationRenderer = "clustered-layers";
      containerRef.current.dataset.stationFeatureCount = String(collection.features.length);
      containerRef.current.dataset.selectedStationCount = String(focusedFeatures.length);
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
  }, [stations, latitude, longitude, highlightedKey, recommendedKey, selectedStationId, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !map.getLayer(CLUSTER_COUNT_LAYER_ID)) return;
    map.setLayoutProperty(
      CLUSTER_COUNT_LAYER_ID,
      "visibility",
      clusterCountVisibility(isTruncated || !clusterCountsVisible),
    );
    if (containerRef.current) {
      containerRef.current.dataset.clusterCountsVisible = String(!isTruncated && clusterCountsVisible);
    }
  }, [clusterCountsVisible, isTruncated, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    const target = validCoordinate(cameraTarget?.latitude, cameraTarget?.longitude);
    if (!map || !mapReady || !target) return;
    viewportIntentRef.current = "search";
    map.flyTo({ center: [target.lon, target.lat], zoom: Math.max(map.getZoom(), 14), duration: 550 });
  }, [cameraTarget?.latitude, cameraTarget?.longitude, cameraTarget?.key, mapReady]);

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
      currentLocationMarkerRef.current = new mapboxgl.Marker({ color: "#2f7df6" })
        .setLngLat([lon, lat])
        .addTo(map);
      currentLocationMarkerRef.current.getElement().classList.add("mapbox-current-location-marker");
    } else {
      currentLocationMarkerRef.current.setLngLat([lon, lat]);
    }
  }, [latitude, longitude, mapReady]);

  useEffect(() => {
    const generation = ++routeGenerationRef.current;
    const map = mapRef.current;
    const origin = validCoordinate(routeOrigin?.latitude, routeOrigin?.longitude);
    const destination = validCoordinate(routeDestination?.latitude, routeDestination?.longitude);
    const setRouteStatus = (status, visible = false) => {
      if (generation !== routeGenerationRef.current) return;
      if (!containerRef.current) return;
      containerRef.current.dataset.routeStatus = status;
      containerRef.current.dataset.routeVisible = String(visible);
      containerRef.current.dataset.routeOriginValid = String(Boolean(origin));
      containerRef.current.dataset.routeDestinationValid = String(Boolean(destination));
    };
    if (!map || !mapReady) {
      setRouteStatus(destination && !origin ? "location-required" : "idle");
      return undefined;
    }
    let cancelled = false;
    let controller;
    const clearRoute = () => {
      if (map.getLayer(ROUTE_LAYER_ID)) map.removeLayer(ROUTE_LAYER_ID);
      if (map.getSource(ROUTE_SOURCE_ID)) map.removeSource(ROUTE_SOURCE_ID);
    };
    const drawRoute = async () => {
      clearRoute();
      if (!destination) {
        setRouteStatus("idle");
        return;
      }
      if (!origin) {
        setRouteStatus("location-required");
        return;
      }
      const token = process.env.NEXT_PUBLIC_MAPBOX_ACCESS_TOKEN;
      controller = new AbortController();
      setRouteStatus("loading");
      try {
        const coordinates = `${origin.lon},${origin.lat};${destination.lon},${destination.lat}`;
        const response = await fetch(`https://api.mapbox.com/directions/v5/mapbox/driving/${coordinates}?geometries=geojson&overview=full&access_token=${encodeURIComponent(token)}`, { signal: controller.signal });
        if (!response.ok) throw new Error("route unavailable");
        const payload = await response.json();
        if (cancelled || generation !== routeGenerationRef.current || !payload.routes?.[0]?.geometry) return;
        map.addSource(ROUTE_SOURCE_ID, { type: "geojson", data: { type: "Feature", properties: {}, geometry: payload.routes[0].geometry } });
        map.addLayer({ id: ROUTE_LAYER_ID, type: "line", source: ROUTE_SOURCE_ID, layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#166534", "line-width": 5, "line-opacity": 0.82 } }, map.getLayer(CLUSTER_LAYER_ID) ? CLUSTER_LAYER_ID : undefined);
        setRouteStatus("ready", true);
        const bounds = new mapboxgl.LngLatBounds();
        payload.routes[0].geometry.coordinates.forEach((point) => bounds.extend(point));
        const mobile = containerRef.current?.clientWidth < 620;
        map.fitBounds(bounds, { padding: mobile ? { top: 64, right: 30, bottom: 250, left: 30 } : 72, maxZoom: 15, duration: 500 });
      } catch (routeError) {
        if (routeError.name !== "AbortError") {
          setRouteStatus("error");
          setError("Chưa thể hiển thị đường đi. Thông tin khoảng cách của hệ thống vẫn được giữ nguyên.");
        }
      }
    };
    drawRoute();
    return () => { cancelled = true; controller?.abort(); };
  }, [routeDestination?.latitude, routeDestination?.longitude, routeOrigin?.latitude, routeOrigin?.longitude, mapReady]);

  function locate() {
    const knownLocation = validCoordinate(latitude, longitude);
    if (knownLocation && mapRef.current) {
      viewportIntentRef.current = "location";
      fitCurrentLocation(mapRef.current, knownLocation.lat, knownLocation.lon);
    }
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
      { enableHighAccuracy: true, maximumAge: 0, timeout: 10_000 },
    );
  }

  return (
    <div className="map-shell">
      {(editable || showLocate) && (
        <div className="map-toolbar">
          <button type="button" className="button button-secondary map-locate-button" onClick={locate} aria-label="Đưa bản đồ về vị trí hiện tại">
            <span aria-hidden="true" /> <b>Vị trí hiện tại</b>
          </button>
          {editable && <small>Nhấp bản đồ để đặt chính xác vị trí trạm</small>}
        </div>
      )}
      {error && <div className="alert alert-error">{error}</div>}
      <div
        ref={containerRef}
        className={`mapbox-map${editable ? "" : " mapbox-map-readonly"}`}
        role="application"
        aria-label={editable ? "Bản đồ Mapbox chọn vị trí" : "Bản đồ Mapbox các trạm sạc; chọn cụm để phóng to"}
      />
    </div>
  );
}

import { mobileStationStatus } from "@/lib/mobile-station-map";

export const DISCOVERY_DEBOUNCE_MS = 250;
export const DISCOVERY_PAGE_LIMIT = 250;

export function clusterCountVisibility(isTruncated) {
  return isTruncated ? "none" : "visible";
}

export function viewportBounds(bounds) {
  if (!bounds) return null;
  const west = Number(bounds.getWest?.() ?? bounds.west);
  const south = Number(bounds.getSouth?.() ?? bounds.south);
  const east = Number(bounds.getEast?.() ?? bounds.east);
  const north = Number(bounds.getNorth?.() ?? bounds.north);
  if (![west, south, east, north].every(Number.isFinite) || west >= east || south >= north) return null;
  return {
    bbox: [west, south, east, north].map((value) => value.toFixed(6)).join(","),
  };
}

export function normalizeDiscoveryStation(station) {
  const operationalId = station.operational_station_id || null;
  const hasEquipment = Array.isArray(station.chargers) && station.chargers.length > 0;
  return {
    ...station,
    discovery_id: station.discovery_id || station.id,
    id: operationalId || station.id,
    status: station.status || station.source_status,
    chargers: station.chargers || [],
    availability_status: station.availability_status || (hasEquipment ? "known" : "unknown"),
  };
}

export function stationFeatureCollection(stations, { selectedId = null, highlightedIds = [], recommendedIds = [] } = {}) {
  const highlighted = new Set(highlightedIds.map(String));
  const recommended = new Set(recommendedIds.map(String));
  return {
    type: "FeatureCollection",
    features: stations.flatMap((station) => {
      const longitude = Number(station.longitude);
      const latitude = Number(station.latitude);
      if (!Number.isFinite(longitude) || !Number.isFinite(latitude)) return [];
      const id = String(station.id);
      return [{
        type: "Feature",
        id,
        geometry: { type: "Point", coordinates: [longitude, latitude] },
        properties: {
          id,
          name: station.name || "",
          selected: id === String(selectedId || ""),
          highlighted: highlighted.has(id),
          recommended: recommended.has(id),
          status: station.status || station.source_status || "unknown",
          markerStatus: mobileStationStatus(station),
        },
      }];
    }),
  };
}

export function partitionStationFeatures(collection) {
  const focusedFeatures = collection.features.filter(
    (feature) => feature.properties.selected || feature.properties.highlighted || feature.properties.recommended,
  );
  const focusedIds = new Set(focusedFeatures.map((feature) => String(feature.properties.id)));
  return {
    clusteredFeatures: collection.features.filter(
      (feature) => !focusedIds.has(String(feature.properties.id)),
    ),
    focusedFeatures,
  };
}

export function createViewportRequestCoordinator({
  fetchPage,
  onData,
  onError,
  delay = DISCOVERY_DEBOUNCE_MS,
  setTimer = setTimeout,
  clearTimer = clearTimeout,
}) {
  let timer = null;
  let controller = null;
  let generation = 0;
  let disposed = false;

  const schedule = (viewport) => {
    generation += 1;
    const requestGeneration = generation;
    if (timer !== null) clearTimer(timer);
    controller?.abort();
    controller = null;
    timer = setTimer(async () => {
      timer = null;
      const currentController = new AbortController();
      controller = currentController;
      try {
        const page = await fetchPage(viewport, currentController.signal);
        if (!disposed && requestGeneration === generation && !currentController.signal.aborted) {
          onData(page, viewport);
        }
      } catch (error) {
        if (error?.name !== "AbortError" && !disposed && requestGeneration === generation) {
          onError(error, viewport);
        }
      } finally {
        if (controller === currentController) controller = null;
      }
    }, delay);
  };

  const dispose = () => {
    disposed = true;
    generation += 1;
    if (timer !== null) clearTimer(timer);
    controller?.abort();
    timer = null;
    controller = null;
  };

  return { schedule, dispose };
}

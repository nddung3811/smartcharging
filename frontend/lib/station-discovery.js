import { formatNumber } from "@/lib/format";

export const DISCOVERY_DEBOUNCE_MS = 250;
export const DISCOVERY_PAGE_LIMIT = 250;

export function stationSummaryData({ available, availabilityKnown, total, route }) {
  const availableCount = Number(available);
  const totalCount = Number(total);
  const hasKnownAvailability = Boolean(availabilityKnown)
    && Number.isFinite(availableCount)
    && Number.isFinite(totalCount)
    && availableCount >= 0
    && totalCount > 0;
  const distance = Number(route?.route_distance_km);
  const duration = Number(route?.route_duration_minutes);

  return {
    availabilityText: hasKnownAvailability
      ? `${availableCount}/${totalCount} cổng trống`
      : "Chưa rõ cổng trống",
    hasKnownAvailability,
    hasAvailableConnector: hasKnownAvailability && availableCount > 0,
    distanceText: route?.route_distance_km != null && Number.isFinite(distance)
      ? formatNumber(distance, " km")
      : "Chưa có khoảng cách",
    durationText: route?.route_duration_minutes != null && Number.isFinite(duration)
      ? formatNumber(duration, " phút")
      : "Chưa có thời gian",
  };
}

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

export function stationFeatureCollection(stations, { selectedId = null, highlightedIds = [] } = {}) {
  const highlighted = new Set(highlightedIds.map(String));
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
          status: station.status || station.source_status || "unknown",
        },
      }];
    }),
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

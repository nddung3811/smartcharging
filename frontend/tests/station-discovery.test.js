import fs from "node:fs";
import path from "node:path";
import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api/domain";
import {
  clusterCountVisibility,
  createViewportRequestCoordinator,
  normalizeDiscoveryStation,
  partitionStationFeatures,
  stationFeatureCollection,
  viewportBounds,
} from "@/lib/station-discovery";
import { useStationDiscovery } from "@/features/stations/useStationDiscovery";

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("station discovery viewport flow", () => {
  it("debounces rapid pan events and requests only the newest bbox", async () => {
    vi.useFakeTimers();
    const fetchPage = vi.fn().mockResolvedValue({ items: [], has_more: false });
    const onData = vi.fn();
    const coordinator = createViewportRequestCoordinator({ fetchPage, onData, onError: vi.fn() });

    coordinator.schedule({ bbox: "105,20,106,21" });
    await vi.advanceTimersByTimeAsync(100);
    coordinator.schedule({ bbox: "106,20,107,21" });
    await vi.advanceTimersByTimeAsync(250);

    expect(fetchPage).toHaveBeenCalledTimes(1);
    expect(fetchPage.mock.calls[0][0]).toEqual({ bbox: "106,20,107,21" });
    expect(onData).toHaveBeenCalledTimes(1);
    coordinator.dispose();
  });

  it("aborts the old request and prevents a stale response from replacing new state", async () => {
    vi.useFakeTimers();
    const first = deferred();
    const second = deferred();
    const signals = [];
    const fetchPage = vi.fn((viewport, signal) => {
      signals.push(signal);
      return viewport.bbox.startsWith("105") ? first.promise : second.promise;
    });
    const onData = vi.fn();
    const coordinator = createViewportRequestCoordinator({ fetchPage, onData, onError: vi.fn() });

    coordinator.schedule({ bbox: "105,20,106,21" });
    await vi.advanceTimersByTimeAsync(250);
    coordinator.schedule({ bbox: "106,20,107,21" });
    expect(signals[0].aborted).toBe(true);
    await vi.advanceTimersByTimeAsync(250);
    second.resolve({ items: [{ id: "new" }], has_more: false });
    await vi.runAllTicks();
    first.resolve({ items: [{ id: "old" }], has_more: false });
    await vi.runAllTicks();

    expect(onData).toHaveBeenCalledTimes(1);
    expect(onData.mock.calls[0][0].items[0].id).toBe("new");
    coordinator.dispose();
  });

  it("loads viewport projection, detail, and recommendation stations lazily", async () => {
    vi.useFakeTimers();
    const discovery = {
      id: "discovery-1",
      operational_station_id: "station-1",
      name: "Station 1",
      latitude: "21",
      longitude: "105.8",
      source_status: "operational",
      capability_connector_types: ["ccs2"],
    };
    vi.spyOn(api, "stationDiscovery").mockResolvedValue({ items: [discovery], has_more: false });
    vi.spyOn(api, "station").mockImplementation(async (id) => ({
      id,
      name: `Operational ${id}`,
      latitude: "21",
      longitude: "105.8",
      status: "active",
      chargers: [],
    }));
    const { result, unmount } = renderHook(() => useStationDiscovery());

    act(() => result.current.requestViewport({ bbox: "105,20,106,22" }));
    await act(() => vi.advanceTimersByTimeAsync(250));
    expect(result.current.stations).toHaveLength(1);
    expect(result.current.stations[0].id).toBe("station-1");

    await act(async () => {
      await result.current.loadDetail(result.current.stations[0]);
    });
    expect(result.current.stations[0].name).toBe("Operational station-1");
    await act(async () => {
      await result.current.loadOperationalStations(["station-2"]);
    });
    expect(result.current.stations.some((item) => item.id === "station-2")).toBe(true);
    unmount();
  });

  it("keeps an empty viewport usable and exposes the newest request error", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "stationDiscovery")
      .mockResolvedValueOnce({ items: [], has_more: false })
      .mockRejectedValueOnce(new Error("viewport unavailable"));
    const { result, unmount } = renderHook(() => useStationDiscovery());

    act(() => result.current.requestViewport({ bbox: "105,20,106,22" }));
    await act(() => vi.advanceTimersByTimeAsync(250));
    expect(result.current.stations).toEqual([]);
    expect(result.current.error).toBeNull();

    act(() => result.current.requestViewport({ bbox: "106,20,107,22" }));
    await act(() => vi.advanceTimersByTimeAsync(250));
    expect(result.current.error?.message).toBe("viewport unavailable");
    expect(result.current.stations).toEqual([]);
    unmount();
  });

  it("keeps viewport discovery data while rendering stations through clustered source layers", () => {
    const stations = Array.from({ length: 19_181 }, (_, index) => ({
      id: `station-${index}`,
      name: `Station ${index}`,
      latitude: 8 + (index % 100) / 10,
      longitude: 102 + (index % 100) / 10,
    }));
    const collection = stationFeatureCollection(stations, {
      selectedId: "station-7",
      highlightedIds: ["station-9"],
      recommendedIds: ["station-9"],
    });
    const mapSource = fs.readFileSync(
      path.resolve(process.cwd(), "components/MapPicker.js"),
      "utf8",
    );

    expect(collection.features).toHaveLength(19_181);
    expect(collection.features[7].properties.selected).toBe(true);
    expect(collection.features[9].properties.highlighted).toBe(true);
    expect(collection.features[9].properties.recommended).toBe(true);
    const partitioned = partitionStationFeatures(collection);
    expect(partitioned.focusedFeatures.map((feature) => feature.properties.id)).toEqual([
      "station-7",
      "station-9",
    ]);
    expect(partitioned.clusteredFeatures).toHaveLength(19_179);
    expect(collection.features[7].properties.markerStatus).toBe("UNKNOWN");
    expect(mapSource).toContain("cluster: true");
    expect(mapSource).toContain('clusterMaxZoom: 15');
    expect(mapSource).toContain('id: CLUSTER_COUNT_LAYER_ID');
    expect(mapSource).toContain('id: STATION_LAYER_ID');
    expect(mapSource).toContain('id: FOCUSED_RING_LAYER_ID');
    expect(mapSource).toContain('id: RECOMMENDED_GLOW_LAYER_ID');
    expect(mapSource).toContain('id: RECOMMENDED_RING_LAYER_ID');
    expect(mapSource).toContain('id: RECOMMENDED_LABEL_LAYER_ID');
    expect(mapSource).toContain('"text-field": "ĐỀ XUẤT"');
    expect(mapSource).toContain('type: "symbol"');
    expect(mapSource).toContain('station-marker-available');
    expect(mapSource).toContain('station-marker-busy');
    expect(mapSource).toContain('station-marker-unavailable');
    expect(mapSource).toContain('createStationMarkerImage');
    expect(mapSource).toContain('"icon-image": stationMarkerImageExpression()');
    expect(mapSource).not.toContain("mapbox-station-marker");
    expect(mapSource.match(/new mapboxgl\.Marker/g)).toHaveLength(2);
    expect(mapSource).toContain("onViewportChangeRef.current?.(viewportBounds(map.getBounds()))");
    expect(mapSource).toContain("cameraStorageKey");
    expect(mapSource).toContain("Hoàng Sa");
    expect(mapSource).toContain("Trường Sa");
    expect(mapSource).toContain("maximumAge: 0");
    expect(mapSource).toContain("fitCurrentLocation(mapRef.current, knownLocation.lat, knownLocation.lon)");
    expect(mapSource).not.toContain("NavigationControl");
    expect(mapSource).not.toContain("Dùng vị trí của bạn để");
  });

  it("hides partial cluster counts when a viewport response is truncated", () => {
    expect(clusterCountVisibility(true)).toBe("none");
    expect(clusterCountVisibility(false)).toBe("visible");
  });

  it("normalizes bbox and keeps operational identity distinct from discovery identity", () => {
    expect(viewportBounds({ west: 105, south: 20, east: 106, north: 22 })).toEqual({
      bbox: "105.000000,20.000000,106.000000,22.000000",
    });
    expect(normalizeDiscoveryStation({ id: "raw", operational_station_id: "operational" })).toMatchObject({
      id: "operational",
      discovery_id: "raw",
    });
  });

  it("does not poll a full station catalog in operator live refresh", () => {
    const source = fs.readFileSync(
      path.resolve(process.cwd(), "features/operator/useOperatorData.js"),
      "utf8",
    );
    expect(source).not.toContain("api.stations(");
    expect(source).toContain("api.stationDiscoverySummary()");
    expect(source).toContain("api.activeSessions()");
    expect(source).toContain("api.optimizationRuns({ limit: 20 })");
  });

  it("loads equipment detail only for the driver's own sessions, never the full catalog", () => {
    const source = fs.readFileSync(
      path.resolve(process.cwd(), "app/dashboard/charging/page.js"),
      "utf8",
    );
    expect(source).not.toContain("api.stations(");
    expect(source).toContain("api.station(id)");
  });
});

"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api/domain";
import {
  createViewportRequestCoordinator,
  DISCOVERY_PAGE_LIMIT,
  normalizeDiscoveryStation,
} from "@/lib/station-discovery";

const VIEWPORT_CACHE_TTL_MS = 30_000;
let viewportCache = null;

export function useStationDiscovery() {
  const cachedViewport = process.env.NODE_ENV === "test" ? null : viewportCache;
  const [viewportStations, setViewportStations] = useState(() => cachedViewport?.stations || []);
  const [details, setDetails] = useState({});
  const [loading, setLoading] = useState(() => !cachedViewport);
  const [error, setError] = useState(null);
  const [hasMore, setHasMore] = useState(() => cachedViewport?.hasMore || false);
  const coordinatorRef = useRef(null);
  const detailControllerRef = useRef(null);
  const routeControllerRef = useRef(null);
  const detailGenerationRef = useRef(0);

  useEffect(() => {
    coordinatorRef.current = createViewportRequestCoordinator({
      fetchPage: (viewport, signal) => api.stationDiscovery(
        { ...viewport, limit: DISCOVERY_PAGE_LIMIT },
        { signal },
      ),
      onData: (page, viewport) => {
        const normalized = page.items.map(normalizeDiscoveryStation);
        viewportCache = {
          viewportKey: viewport?.bbox,
          stations: normalized,
          hasMore: page.has_more,
          cachedAt: Date.now(),
        };
        setViewportStations(normalized);
        setHasMore(page.has_more);
        setLoading(false);
        setError(null);
      },
      onError: (requestError) => {
        setLoading(false);
        setError(requestError);
      },
    });
    return () => {
      coordinatorRef.current?.dispose();
      detailControllerRef.current?.abort();
      routeControllerRef.current?.abort();
    };
  }, []);

  const requestViewport = useCallback((viewport) => {
    if (!viewport?.bbox) return;
    if (
      process.env.NODE_ENV !== "test"
      && viewportCache?.viewportKey === viewport.bbox
      && Date.now() - viewportCache.cachedAt < VIEWPORT_CACHE_TTL_MS
    ) return;
    setLoading(true);
    setError(null);
    coordinatorRef.current?.schedule(viewport);
  }, []);

  const loadOperationalStations = useCallback(async (ids) => {
    const uniqueIds = [...new Set((ids || []).filter(Boolean).map(String))];
    if (!uniqueIds.length) return [];
    const loaded = await Promise.all(uniqueIds.map((id) => api.station(id)));
    setDetails((current) => ({
      ...current,
      ...Object.fromEntries(loaded.map((station) => [String(station.id), station])),
    }));
    return loaded;
  }, []);

  const loadDetail = useCallback(async (station) => {
    if (!station) return null;
    detailGenerationRef.current += 1;
    const generation = detailGenerationRef.current;
    detailControllerRef.current?.abort();
    const controller = new AbortController();
    detailControllerRef.current = controller;
    try {
      const detail = station.operational_station_id || station.chargers?.length
        ? await api.station(station.operational_station_id || station.id, { signal: controller.signal })
        : normalizeDiscoveryStation(
          await api.stationDiscoveryDetail(station.discovery_id || station.id, { signal: controller.signal }),
        );
      if (generation !== detailGenerationRef.current || controller.signal.aborted) return null;
      setDetails((current) => ({
        ...current,
        [String(detail.id)]: { ...(current[String(detail.id)] || {}), ...detail },
      }));
      return detail;
    } catch (detailError) {
      if (detailError?.name === "AbortError") return null;
      throw detailError;
    } finally {
      if (detailControllerRef.current === controller) detailControllerRef.current = null;
    }
  }, []);

  const loadRoute = useCallback(async (station, location) => {
    const discoveryId = station?.discovery_id;
    if (!discoveryId || location?.latitude == null || location?.longitude == null) return null;
    routeControllerRef.current?.abort();
    const controller = new AbortController();
    routeControllerRef.current = controller;
    try {
      const route = await api.stationDiscoveryRoute(
        discoveryId,
        location.latitude,
        location.longitude,
        { signal: controller.signal },
      );
      if (controller.signal.aborted) return null;
      setDetails((current) => ({
        ...current,
        [String(station.id)]: { ...(current[String(station.id)] || {}), ...route },
      }));
      return route;
    } catch (routeError) {
      if (routeError?.name === "AbortError") return null;
      throw routeError;
    } finally {
      if (routeControllerRef.current === controller) routeControllerRef.current = null;
    }
  }, []);

  const mergeStations = useCallback((stations) => {
    setDetails((current) => ({
      ...current,
      ...Object.fromEntries((stations || []).map((station) => [String(station.id), station])),
    }));
  }, []);

  const removeStation = useCallback((stationId) => {
    const id = String(stationId);
    setViewportStations((current) => current.filter((station) => String(station.id) !== id));
    setDetails((current) => Object.fromEntries(
      Object.entries(current).filter(([detailId]) => detailId !== id),
    ));
  }, []);

  const stations = useMemo(() => {
    const values = new Map(viewportStations.map((station) => [String(station.id), station]));
    Object.entries(details).forEach(([id, detail]) => values.set(id, {
      ...(values.get(id) || {}),
      ...detail,
    }));
    return [...values.values()];
  }, [details, viewportStations]);

  return {
    stations,
    loading,
    error,
    hasMore,
    requestViewport,
    loadDetail,
    loadRoute,
    loadOperationalStations,
    mergeStations,
    removeStation,
  };
}

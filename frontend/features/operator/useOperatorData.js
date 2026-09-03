"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/domain";

export function useOperatorData(interval = 5000) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);

  const refreshLive = useCallback(async () => {
    if (typeof document !== "undefined" && document.hidden) return;
    const [sessions, schedules] = await Promise.all([api.activeSessions(), api.schedules()]);
    setData((current) => current ? { ...current, sessions, schedules } : current);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [networkSummary, sessions, schedules, optimizationRuns] = await Promise.all([
        api.stationDiscoverySummary(),
        api.activeSessions(),
        api.schedules(),
        api.optimizationRuns({ limit: 20 }),
      ]);
      setData({ networkSummary, sessions, schedules, optimizationRuns });
      setError(null);
    } catch (refreshError) {
      setError(refreshError);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    const liveRefresh = () => refreshLive().catch(setError);
    const timer = setInterval(liveRefresh, interval);
    document.addEventListener("visibilitychange", liveRefresh);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", liveRefresh);
    };
  }, [interval, refresh, refreshLive]);

  return { data, error, loading, refresh };
}

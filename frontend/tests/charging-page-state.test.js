import { describe, expect, it } from "vitest";

import {
  estimatedVehicleRangeKm,
  isRecentNoShow,
  partitionChargingSchedules,
  sessionDurationMinutes,
} from "@/lib/charging-page";

describe("charging page state mapping", () => {
  const now = new Date("2026-09-01T12:00:00Z").getTime();

  it("separates upcoming, live bridges and active schedules without sessions", () => {
    const groups = partitionChargingSchedules([
      { id: "proposed", status: "proposed" },
      { id: "confirmed", status: "confirmed" },
      { id: "live", status: "active" },
      { id: "waiting", status: "active" },
      { id: "done", status: "completed" },
    ], [{ id: "session", schedule_id: "live" }], now);

    expect(groups.upcoming.map((item) => item.id)).toEqual(["proposed", "confirmed"]);
    expect(groups.activeWithSession.map((item) => item.id)).toEqual(["live"]);
    expect(groups.activeWithoutSession.map((item) => item.id)).toEqual(["waiting"]);
  });

  it("shows no-show notices only when a reliable timestamp is within 24 hours", () => {
    const recent = { id: "recent", status: "cancelled", release_reason: "no_show", released_at: "2026-09-01T00:30:00Z" };
    const old = { id: "old", status: "cancelled", release_reason: "no_show", released_at: "2026-08-30T00:00:00Z" };
    const undated = { id: "undated", status: "cancelled", release_reason: "no_show" };

    expect(isRecentNoShow(recent, now)).toBe(true);
    expect(isRecentNoShow(old, now)).toBe(false);
    expect(isRecentNoShow(undated, now)).toBe(false);
    expect(partitionChargingSchedules([recent, old, undated], [], now).noShowNotices).toEqual([recent]);
  });

  it("derives actual duration and estimated range only from available real fields", () => {
    expect(sessionDurationMinutes({ started_at: "2026-09-01T10:00:00Z", ended_at: "2026-09-01T10:54:00Z" })).toBe(54);
    expect(estimatedVehicleRangeKm({ battery_capacity_kwh: 60, energy_consumption_kwh_per_100_km: 15 }, 50)).toBe(200);
    expect(estimatedVehicleRangeKm({}, 50)).toBeNull();
  });
});

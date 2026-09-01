import { describe, expect, it } from "vitest";

import {
  filterMobileStations,
  includeRequiredStations,
  mobileStationStatus,
  summarizeMobileStations,
  toMobileStation,
} from "@/lib/mobile-station-map";
import { mockMobileStationPresentation } from "@/lib/mobile-station-mock";

const station = {
  id: "station-1",
  name: "Trạm Hàn Thuyên",
  address: "Hai Bà Trưng, Hà Nội",
  route_distance_km: "1.2",
  chargers: [{
    connectors: [
      { connector_type: "ccs2", status: "available", max_power_kw: "150" },
      { connector_type: "ccs2", status: "charging", max_power_kw: "150" },
    ],
  }],
};

describe("mobile station map data boundary", () => {
  it("keeps chatbot recommendations in the map source even when nearby stations exist", () => {
    const nearby = [{ id: "nearby", name: "Nearby" }];
    const recommendations = [{ id: "recommended", name: "Recommended" }];
    const source = includeRequiredStations(nearby, recommendations);

    expect(source.map((item) => item.id)).toEqual([
      "nearby",
      "recommended",
    ]);
    expect(filterMobileStations(source, {
      query: "does not match",
      filter: "dc",
      requiredIds: ["recommended"],
    }).map((item) => item.id)).toEqual(["recommended"]);
  });

  it("maps only real operational station facts into the mobile contract", () => {
    expect(toMobileStation(station)).toMatchObject({
      distanceKm: 1.2,
      chargerType: "DC",
      maxPowerKw: 150,
      availablePorts: 1,
      totalPorts: 2,
      mobileStatus: "AVAILABLE",
    });
  });

  it("distinguishes busy, full, and unknown without inventing availability", () => {
    expect(mobileStationStatus({ chargers: [{ connectors: [{ status: "charging" }] }] })).toBe("BUSY");
    expect(mobileStationStatus({ chargers: [{ connectors: [{ status: "faulted" }] }] })).toBe("FULL");
    expect(mobileStationStatus({ status: "active", chargers: [] })).toBe("UNKNOWN");
  });

  it("filters by searchable API fields and connector capability", () => {
    const items = [toMobileStation(station), toMobileStation({ ...station, id: "station-2", name: "AC Hồ Tây", chargers: [], capability_connector_types: ["type_2"] })];
    expect(filterMobileStations(items, { query: "hàn thuyên", filter: "dc" }).map((item) => item.id)).toEqual(["station-1"]);
    expect(filterMobileStations(items, { filter: "ac" }).map((item) => item.id)).toEqual(["station-2"]);
  });

  it("summarizes visible stations and keeps presentation mocks deterministic", () => {
    const items = [
      { mobileStatus: "AVAILABLE" },
      { mobileStatus: "BUSY" },
      { mobileStatus: "UNKNOWN" },
      { mobileStatus: "FULL" },
    ];
    expect(summarizeMobileStations(items)).toEqual({ total: 4, available: 1, busy: 1, full: 1 });
    expect(mockMobileStationPresentation(station)).toEqual(mockMobileStationPresentation(station));
    expect(mockMobileStationPresentation({ ...station, rating: 5, amenities: [] })).toEqual({});
  });
});

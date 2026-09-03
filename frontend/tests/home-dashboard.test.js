import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api/domain";
import { loadHomeDashboard, pickDefaultVehicle } from "@/lib/home-dashboard";

vi.mock("@/lib/api/domain", () => ({
  api: {
    vehicles: vi.fn(), mySessions: vi.fn(), mySchedules: vi.fn(),
    chargingRequests: vi.fn(), mySessionHistory: vi.fn(),
    nearbyStations: vi.fn(), station: vi.fn(),
  },
}));

const vehicle = {
  id: "vehicle-1", current_soc: 50, license_plate: "30E-036.15",
  vehicle_model: { display_name: "VinFast VF 8", battery_capacity_kwh: 80, energy_consumption_kwh_per_100_km: 20 },
};
const station = { id: "station-1", name: "Trạm Hồ Gươm", chargers: [] };

describe("loadHomeDashboard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.vehicles.mockResolvedValue([vehicle]);
    api.mySessions.mockResolvedValue([]);
    api.mySchedules.mockResolvedValue([]);
    api.chargingRequests.mockResolvedValue([]);
    api.mySessionHistory.mockResolvedValue([]);
    api.nearbyStations.mockResolvedValue([]);
    api.station.mockResolvedValue(station);
  });

  it("uses existing APIs and derives the selected vehicle overview", async () => {
    api.mySessionHistory.mockResolvedValue([{
      delivered_energy_kwh: 22.5,
      actual_cost: 120000,
      started_at: "2026-08-31T08:00:00Z",
      ended_at: "2026-08-31T09:30:00Z",
    }]);
    const result = await loadHomeDashboard({ latitude: 21.02, longitude: 105.84, selectedVehicleId: "vehicle-1" });

    expect(api.nearbyStations).toHaveBeenCalledWith(21.02, 105.84, 10);
    expect(result.vehicle.estimatedRangeKm).toBe(200);
    expect(result.vehicle.isDefault).toBe(true);
    expect(result.quickStats).toMatchObject({ energyKwh: 22.5, durationMinutes: 90, totalCost: 120000, sessions: 1 });
    expect(result.assistant.source).toBe("mock");
  });

  it("shows only the existing selected vehicle as Home default when the API has no default field", async () => {
    const otherVehicle = {
      ...vehicle,
      id: "vehicle-2",
      vehicle_model: { ...vehicle.vehicle_model, display_name: "VinFast VF 7" },
    };
    api.vehicles.mockResolvedValue([vehicle, otherVehicle]);

    const result = await loadHomeDashboard({ selectedVehicleId: "vehicle-2" });

    expect(result.vehicle).toMatchObject({ id: "vehicle-2", isDefault: true });
    expect(result).not.toHaveProperty("vehicles");
  });

  it("prefers an explicit backend default when the field becomes available", () => {
    const selected = { ...vehicle, id: "selected" };
    const backendDefault = { ...vehicle, id: "default", is_default: true };

    expect(pickDefaultVehicle([selected, backendDefault], "selected")).toMatchObject({
      id: "default",
      isDefault: true,
    });
  });

  it("returns all active charging sessions while keeping one default vehicle", async () => {
    const otherVehicle = { ...vehicle, id: "vehicle-2" };
    api.vehicles.mockResolvedValue([vehicle, otherVehicle]);
    api.mySessions.mockResolvedValue([
      { id: "session-1", vehicle_id: "vehicle-1", station_id: "station-1", status: "charging", current_soc: 60 },
      { id: "session-2", vehicle_id: "vehicle-2", station_id: "station-1", status: "charging", current_soc: 70 },
    ]);

    const result = await loadHomeDashboard({ selectedVehicleId: "vehicle-1" });

    expect(result.activeSessions).toHaveLength(2);
    expect(result.activeSessions.map((item) => item.vehicle.id)).toEqual(["vehicle-1", "vehicle-2"]);
    expect(result.vehicle.id).toBe("vehicle-1");
  });

  it("surfaces a verified cached offer without claiming it was accepted", async () => {
    const result = await loadHomeDashboard({
      agentState: { verifiedOffers: [{ station_id: "station-1", route_duration_minutes: 12 }] },
    });

    expect(api.station).toHaveBeenCalledWith("station-1");
    expect(result.assistant).toMatchObject({ source: "verified-cache", title: "Trạm Hồ Gươm", actionLabel: "Xem đề xuất" });
    expect(result.assistant.description).toContain("trước khi xác nhận");
  });
});

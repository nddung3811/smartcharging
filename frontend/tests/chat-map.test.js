import { describe, expect, it } from "vitest";
import { getChatMapActionLabel } from "@/lib/chat-map";

describe("getChatMapActionLabel", () => {
  it.each(["station", "directions"])(
    "shows the shared view-map action for %s chat responses",
    (mapPresentation) => {
      expect(getChatMapActionLabel({
        stationIds: ["station-1"],
        mapPresentation,
      })).toBe("Xem trên bản đồ");
    },
  );

  it("keeps the recommendation action and schedule guard", () => {
    expect(getChatMapActionLabel({
      stationIds: ["station-1"],
      mapPresentation: "recommendations",
    })).toBe("Xem trên bản đồ");
    expect(getChatMapActionLabel({
      stationIds: ["station-1"],
      mapPresentation: "recommendations",
      chargingScheduleId: "schedule-1",
    })).toBeNull();
  });

  it("does not show an action without a supported map payload", () => {
    expect(getChatMapActionLabel({ stationIds: [] })).toBeNull();
    expect(getChatMapActionLabel({
      stationIds: ["station-1"],
      mapPresentation: "unknown",
    })).toBeNull();
  });
});

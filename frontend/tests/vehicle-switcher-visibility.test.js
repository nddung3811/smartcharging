import { describe, expect, it } from "vitest";

import { isVehicleTriggerVisible } from "@/lib/vehicle-switcher";

describe("vehicle switcher page visibility", () => {
  it("hides the floating trigger on notifications and other page-owned vehicle contexts", () => {
    expect(isVehicleTriggerVisible("/notifications")).toBe(false);
    expect(isVehicleTriggerVisible("/dashboard/charging")).toBe(false);
    expect(isVehicleTriggerVisible("/dashboard/vehicles")).toBe(false);
    expect(isVehicleTriggerVisible("/profile")).toBe(false);
  });

  it("keeps the trigger on resident pages that still use the global selector", () => {
    expect(isVehicleTriggerVisible("/dashboard/home")).toBe(true);
  });
});

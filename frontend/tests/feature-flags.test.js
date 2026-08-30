import { describe, expect, it } from "vitest";

import { isChargingRequestFormEnabled } from "@/lib/feature-flags";

describe("charging request form feature flag", () => {
  it("enables the form only for the exact build-time value true", () => {
    expect(isChargingRequestFormEnabled("true")).toBe(true);
  });

  it("defaults to disabled for false, missing, or differently-cased values", () => {
    expect(isChargingRequestFormEnabled("false")).toBe(false);
    expect(isChargingRequestFormEnabled(undefined)).toBe(false);
    expect(isChargingRequestFormEnabled("TRUE")).toBe(false);
  });
});

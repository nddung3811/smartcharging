import { afterEach, describe, expect, it, vi } from "vitest";

import { geocodeAddress } from "@/lib/geocoding";
import { api } from "@/lib/api/domain";

afterEach(() => vi.restoreAllMocks());

describe("form geocoding boundary", () => {
  it("uses the authenticated canonical API for explicit user confirmation", async () => {
    const request = vi.spyOn(api, "geocodeAddress").mockResolvedValue({
      result: {
        latitude: 20.985,
        longitude: 105.848,
        label: "Hoàng Mai, Hà Nội",
      },
    });

    await expect(geocodeAddress(" quanh  Hoàng Mai ")).resolves.toEqual({
      latitude: 20.985,
      longitude: 105.848,
      label: "Hoàng Mai, Hà Nội",
    });
    expect(request).toHaveBeenCalledWith({ query: "quanh Hoàng Mai" });
  });

  it("never invents coordinates when the provider has no result", async () => {
    vi.spyOn(api, "geocodeAddress").mockResolvedValue({ result: null });
    await expect(geocodeAddress("Hoàng Mai")).resolves.toBeNull();
  });
});

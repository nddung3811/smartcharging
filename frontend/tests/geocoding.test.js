import { describe, expect, it, vi } from "vitest";

import { geocodeAddress } from "@/lib/geocoding";

describe("form geocoding boundary", () => {
  it("returns provider coordinates for explicit user confirmation", async () => {
    const fetchImpl = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        features: [{
          geometry: { coordinates: [105.848, 20.985] },
          properties: { full_address: "Hoàng Mai, Hà Nội" },
        }],
      }),
    });

    await expect(geocodeAddress(" quanh  Hoàng Mai ", "public-token", fetchImpl)).resolves.toEqual({
      latitude: 20.985,
      longitude: 105.848,
      label: "Hoàng Mai, Hà Nội",
      source: "mapbox_geocoding",
    });
    expect(fetchImpl.mock.calls[0][0]).toContain("q=quanh+Ho%C3%A0ng+Mai");
  });

  it("never invents coordinates when the provider has no result", async () => {
    const fetchImpl = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ features: [] }) });
    await expect(geocodeAddress("Hoàng Mai", "public-token", fetchImpl)).rejects.toThrow(
      "Không tìm thấy địa điểm phù hợp",
    );
  });
});

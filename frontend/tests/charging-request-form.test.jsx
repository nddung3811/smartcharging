import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChargingRequestForm } from "@/components/ChargingRequestForm";
import { api } from "@/lib/api/domain";

const vehicle = {
  id: "vehicle-1",
  current_soc: 18,
  vehicle_model: { display_name: "VinFast VF 7 Plus" },
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("ChargingRequestForm", () => {
  it("uses canonical create/recommend APIs and publishes verified offers", async () => {
    vi.spyOn(api, "vehicles").mockResolvedValue([vehicle]);
    vi.spyOn(api, "chargingRequests").mockResolvedValue([]);
    const create = vi.spyOn(api, "createChargingRequest").mockResolvedValue({
      id: "request-1",
      status: "pending",
      departure_time: "2026-08-31T10:00:00Z",
    });
    vi.spyOn(api, "recommendChargingRequest").mockResolvedValue({
      offers: [{ id: "offer-1", station_id: "station-1" }],
    });
    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: {
        getCurrentPosition: (success) => success({
          coords: { latitude: 20.985, longitude: 105.848, accuracy: 12 },
          timestamp: Date.now(),
        }),
      },
    });
    const onRecommended = vi.fn();
    const onClose = vi.fn();
    render(<ChargingRequestForm open onClose={onClose} onRecommended={onRecommended} />);

    await screen.findByText("VinFast VF 7 Plus");
    fireEvent.click(screen.getByRole("button", { name: "Dùng vị trí hiện tại" }));
    await screen.findByText("✓ Vị trí hiện tại");
    fireEvent.change(screen.getByLabelText("Hoàn tất trước"), {
      target: { value: "2099-08-31T17:30" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Tìm phương án" }));

    await waitFor(() => expect(onRecommended).toHaveBeenCalledTimes(1));
    expect(create).toHaveBeenCalledTimes(1);
    expect(create.mock.calls[0][0]).toMatchObject({
      vehicle_id: "vehicle-1",
      current_soc: 18,
      target_soc: 80,
      origin_latitude: 20.985,
      origin_longitude: 105.848,
      source: "form",
    });
    expect(create.mock.calls[0][1]).toEqual(expect.any(String));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("loads the latest durable request when reopened", async () => {
    vi.spyOn(api, "vehicles").mockResolvedValue([vehicle]);
    vi.spyOn(api, "chargingRequests").mockResolvedValue([{
      id: "request-1",
      status: "scheduled",
      departure_time: "2099-08-31T10:00:00Z",
    }]);
    render(<ChargingRequestForm open onClose={() => {}} onRecommended={() => {}} />);
    expect(await screen.findByText(/Yêu cầu gần nhất:/)).toHaveTextContent("Đã lập lịch");
  });
});

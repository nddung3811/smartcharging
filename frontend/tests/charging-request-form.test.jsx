import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChargingRequestForm } from "@/components/ChargingRequestForm";
import { api } from "@/lib/api/domain";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const vehicle = {
  id: "vehicle-1",
  current_soc: 18,
  vehicle_model: { display_name: "VinFast VF 7 Plus" },
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  push.mockReset();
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
    fireEvent.change(screen.getByLabelText("Ngày hoàn tất"), { target: { value: "2099-08-31" } });
    fireEvent.change(screen.getByLabelText("Giờ hoàn tất"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Phút hoàn tất"), { target: { value: "30" } });
    fireEvent.change(screen.getByLabelText("AM hoặc PM"), { target: { value: "PM" } });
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

  it("defaults target SoC to 100 at or above 80 percent and exposes explicit AM/PM controls", async () => {
    vi.spyOn(api, "vehicles").mockResolvedValue([{ ...vehicle, current_soc: 80 }]);
    vi.spyOn(api, "chargingRequests").mockResolvedValue([]);
    render(<ChargingRequestForm open onClose={() => {}} onRecommended={() => {}} />);

    await screen.findByText("VinFast VF 7 Plus");
    expect(screen.getByLabelText("Pin mục tiêu (%)")).toHaveValue(100);
    expect(screen.getByLabelText("AM hoặc PM")).toHaveTextContent("AM");
    expect(screen.getByLabelText("AM hoặc PM")).toHaveTextContent("PM");

    const select = vi.spyOn(HTMLInputElement.prototype, "select");
    fireEvent.focus(screen.getByLabelText("Giờ hoàn tất"));
    fireEvent.focus(screen.getByLabelText("Phút hoàn tất"));
    expect(select).toHaveBeenCalledTimes(2);

    fireEvent.change(screen.getByLabelText("Giờ hoàn tất"), { target: { value: "a19" } });
    expect(screen.getByLabelText("Giờ hoàn tất")).toHaveValue("12");
    fireEvent.change(screen.getByLabelText("Phút hoàn tất"), { target: { value: "x78" } });
    expect(screen.getByLabelText("Phút hoàn tất")).toHaveValue("59");
    fireEvent.change(screen.getByLabelText("Phút hoàn tất"), { target: { value: "" } });
    fireEvent.blur(screen.getByLabelText("Phút hoàn tất"));
    expect(screen.getByLabelText("Phút hoàn tất")).toHaveValue("00");

    fireEvent.change(screen.getByLabelText("Pin hiện tại (%)"), { target: { value: "79.9" } });
    expect(screen.getByLabelText("Pin mục tiêu (%)")).toHaveValue(80);
    fireEvent.change(screen.getByLabelText("Pin hiện tại (%)"), { target: { value: "85" } });
    expect(screen.getByLabelText("Pin mục tiêu (%)")).toHaveValue(100);
  });

  it("shows loading, then a clear add-vehicle CTA instead of an empty select", async () => {
    let resolveVehicles;
    vi.spyOn(api, "vehicles").mockImplementation(() => new Promise((resolve) => { resolveVehicles = resolve; }));
    vi.spyOn(api, "chargingRequests").mockResolvedValue([]);
    render(<ChargingRequestForm open onClose={() => {}} onRecommended={() => {}} />);

    expect(await screen.findByRole("status")).toHaveTextContent("Đang tải danh sách xe");
    resolveVehicles([]);
    expect(await screen.findByText("Bạn chưa thêm xe")).toBeVisible();
    expect(screen.queryByLabelText("Xe")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Thêm xe ngay" }));
    expect(push).toHaveBeenCalledWith("/dashboard/vehicles?return_to=charging-request");
  });

  it("keeps a vehicle API failure distinct from an empty garage", async () => {
    vi.spyOn(api, "vehicles").mockRejectedValue(new Error("Không kết nối được garage"));
    vi.spyOn(api, "chargingRequests").mockResolvedValue([]);
    render(<ChargingRequestForm open onClose={() => {}} onRecommended={() => {}} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Không thể tải danh sách xe");
    expect(screen.queryByText("Bạn chưa thêm xe")).not.toBeInTheDocument();
  });

  it("uses backend geocoding and displays provider failures without a fake candidate", async () => {
    vi.spyOn(api, "vehicles").mockResolvedValue([vehicle]);
    vi.spyOn(api, "chargingRequests").mockResolvedValue([]);
    const geocode = vi.spyOn(api, "geocodeAddress")
      .mockResolvedValueOnce({ result: { latitude: 20.985, longitude: 105.848, label: "Lương Khánh Thiện, Hà Nội" } })
      .mockRejectedValueOnce(new Error("Dịch vụ tìm địa chỉ tạm thời không khả dụng. Hãy thử lại hoặc dùng vị trí hiện tại."));
    render(<ChargingRequestForm open onClose={() => {}} onRecommended={() => {}} />);

    await screen.findByText("VinFast VF 7 Plus");
    fireEvent.change(screen.getByLabelText("Hoặc nhập địa chỉ/khu vực"), {
      target: { value: "số 10 ngách 5 ngõ 22 Lương Khánh Thiện" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Tìm" }));
    expect(await screen.findByText("Lương Khánh Thiện, Hà Nội")).toBeVisible();
    expect(geocode).toHaveBeenCalledWith({ query: "số 10 ngách 5 ngõ 22 Lương Khánh Thiện" });

    fireEvent.change(screen.getByLabelText("Hoặc nhập địa chỉ/khu vực"), { target: { value: "Hoàng Mai" } });
    fireEvent.click(screen.getByRole("button", { name: "Tìm" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Dịch vụ tìm địa chỉ tạm thời không khả dụng");
    expect(screen.queryByText("Dùng địa điểm này")).not.toBeInTheDocument();
  });
});

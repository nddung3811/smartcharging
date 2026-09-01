import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { isVisibleChargingSchedule, ScheduleCard } from "@/components/ScheduleCard";

const schedule = {
  status: "cancelled",
  release_reason: "no_show",
  arrival_due_at: "2026-08-29T08:00:00Z",
  hold_until: "2026-08-29T08:15:00Z",
  planned_start_time: "2026-08-29T08:10:00Z",
  planned_end_time: "2026-08-29T09:00:00Z",
  expected_energy_kwh: "20",
  expected_final_soc: "80",
  expected_cost: "50000",
  optimization_reason: {},
};

afterEach(cleanup);

describe("ScheduleCard reservation state", () => {
  it("shows the durable hold window and truthful no-show release", () => {
    render(<ScheduleCard schedule={schedule} />);

    expect(screen.getByText("Đến trạm trước")).toBeInTheDocument();
    expect(screen.getByText("Giữ chỗ đến")).toBeInTheDocument();
    expect(screen.getByText(/Lịch đã được giải phóng do chưa check-in/)).toBeInTheDocument();
  });

  it("keeps an active schedule visible and labels it as in progress", () => {
    const activeSchedule = { ...schedule, status: "active", release_reason: null };

    expect(isVisibleChargingSchedule(activeSchedule)).toBe(true);
    render(<ScheduleCard schedule={activeSchedule} />);

    expect(screen.getByRole("heading", { name: "Lịch sạc đang thực hiện" })).toBeInTheDocument();
  });

  it("uses lifecycle-specific headings and hides terminal schedules without no-show context", () => {
    expect(isVisibleChargingSchedule({ status: "proposed" })).toBe(true);
    expect(isVisibleChargingSchedule({ status: "confirmed" })).toBe(true);
    expect(isVisibleChargingSchedule({ status: "completed" })).toBe(false);
    expect(isVisibleChargingSchedule({ status: "cancelled", release_reason: "no_show" })).toBe(true);

    const view = render(<ScheduleCard schedule={{ ...schedule, status: "proposed", release_reason: null }} />);
    expect(view.getByRole("heading", { name: "Phương án sạc đề xuất" })).toBeInTheDocument();
    view.rerender(<ScheduleCard schedule={{ ...schedule, status: "confirmed", release_reason: null }} />);
    expect(view.getByRole("heading", { name: "Lịch sạc đã xác nhận" })).toBeInTheDocument();
    view.rerender(<ScheduleCard schedule={schedule} />);
    expect(view.getByRole("heading", { name: "Lịch sạc đã giải phóng" })).toBeInTheDocument();
  });
});

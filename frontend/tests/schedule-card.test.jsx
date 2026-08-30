import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ScheduleCard } from "@/components/ScheduleCard";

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

describe("ScheduleCard reservation state", () => {
  it("shows the durable hold window and truthful no-show release", () => {
    render(<ScheduleCard schedule={schedule} />);

    expect(screen.getByText("Đến trạm trước")).toBeInTheDocument();
    expect(screen.getByText("Giữ chỗ đến")).toBeInTheDocument();
    expect(screen.getByText(/Lịch đã được giải phóng do chưa check-in/)).toBeInTheDocument();
  });
});

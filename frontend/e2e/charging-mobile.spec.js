import { expect, test } from "@playwright/test";

const vehicleId = "22222222-2222-4222-8222-222222222222";
const otherVehicleId = "22222222-2222-4222-8222-222222222223";
const stationId = "11111111-1111-4111-8111-111111111111";
const scheduleId = "33333333-3333-4333-8333-333333333333";
const resident = { id: "user-1", email: "resident@example.com", full_name: "Nguyễn Minh", role: "resident" };
const vehicles = [
  { id: vehicleId, current_soc: 64, license_plate: "30A-123.45", battery_capacity_kwh: 80, energy_consumption_kwh_per_100_km: 20, vehicle_model: { display_name: "Nerio Green" } },
  { id: otherVehicleId, current_soc: 72, license_plate: "30A-678.90", battery_capacity_kwh: 70, energy_consumption_kwh_per_100_km: 17, vehicle_model: { display_name: "VF 8 The All New" } },
];
const station = { id: stationId, name: "Trạm Hàn Thuyên", chargers: [{ id: "charger-1", name: "DC 150 kW", max_power_kw: 150, connectors: [{ id: "connector-1", max_power_kw: 150 }] }] };
const session = {
  id: "session-1", schedule_id: scheduleId, vehicle_id: vehicleId, station_id: stationId,
  charger_id: "charger-1", connector_id: "connector-1", status: "charging",
  current_soc: 64, target_soc: 95, current_power_kw: 82, delivered_energy_kwh: 40.5,
  started_at: "2026-09-01T10:00:00Z",
};

function fulfill(route, body) { return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) }); }

async function installCharging(page) {
  const recent = new Date(Date.now() - 60 * 60 * 1000).toISOString();
  await page.addInitScript(({ selectedVehicle }) => {
    sessionStorage.setItem("smart_city_ev_access_token", "charging-fixture-token");
    localStorage.setItem("smartcharging:selected-vehicle", selectedVehicle);
  }, { selectedVehicle: vehicleId });
  await page.route("**/api/v1/**", (route) => {
    const endpoint = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") return fulfill(route, resident);
    if (endpoint === "/vehicles") return fulfill(route, vehicles);
    if (endpoint === "/charging-sessions/mine") return fulfill(route, [session]);
    if (endpoint === "/charging-sessions/mine/history") return fulfill(route, [{ ...session, id: "history-1", status: "completed", current_soc: 95, end_soc: 95, ended_at: "2026-08-30T10:54:00Z", started_at: "2026-08-30T10:00:00Z", actual_cost: 262080 }]);
    if (endpoint === "/charging-schedules/mine") return fulfill(route, [
      { id: scheduleId, status: "active", station_id: stationId, planned_start_time: "2026-09-01T10:00:00Z", planned_end_time: "2026-09-01T11:00:00Z", expected_energy_kwh: 42, expected_final_soc: 95, expected_cost: 193317 },
      { id: "upcoming", status: "confirmed", station_id: stationId, arrival_due_at: "2026-09-02T10:00:00Z", hold_until: "2026-09-02T10:15:00Z", planned_start_time: "2026-09-02T10:10:00Z", planned_end_time: "2026-09-02T11:00:00Z", expected_energy_kwh: 30, expected_final_soc: 80, expected_cost: 120000, optimization_reason: {} },
      { id: "no-show", status: "cancelled", station_id: stationId, release_reason: "no_show", released_at: recent, updated_at: recent },
    ]);
    if (endpoint === `/stations/${stationId}`) return fulfill(route, station);
    if (endpoint === `/charging-sessions/${session.id}/summary`) return fulfill(route, { estimated_current_total: 156280, estimated_completion_at: "2026-09-01T11:15:00Z" });
    if (endpoint === "/notifications" || endpoint === "/conversations") return fulfill(route, []);
    return fulfill(route, []);
  });
}

for (const width of [320, 360, 375, 390, 430]) {
  test(`charging page is readable without horizontal overflow at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 780 });
    await installCharging(page);
    await page.goto("/dashboard/charging");
    await expect(page.getByText("Theo dõi và quản lý quá trình sạc", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "SẠC" })).toHaveCount(0);
    await expect(page.getByText("Tạm tính", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);

    await page.getByRole("tab", { name: "Lịch sạc" }).click();
    await expect(page.getByText("Phiên sạc đang diễn ra")).toBeVisible();
    await expect(page.getByText("Chi phí dự kiến", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Lịch sạc đang thực hiện" })).toHaveCount(0);

    await page.getByRole("tab", { name: "Lịch sử" }).click();
    await expect(page.getByText("Tổng chi phí thực tế", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  });
}

test("vehicle selection is committed only after the bottom-sheet CTA", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 780 });
  await installCharging(page);
  await page.goto("/dashboard/charging");
  await page.getByRole("button", { name: /Đổi xe/ }).click();
  const sheet = page.getByRole("dialog", { name: "Chọn xe đang sử dụng" });
  await expect(sheet).toBeVisible();
  await sheet.getByRole("radio", { name: /VF 8 The All New/ }).click();
  expect(await page.evaluate(() => localStorage.getItem("smartcharging:selected-vehicle"))).toBe(vehicleId);
  await sheet.getByRole("button", { name: "Sử dụng xe này" }).click();
  await expect(sheet).toBeHidden();
  await expect(page.getByLabel("Xe đang dùng").getByText("VF 8 The All New", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("smartcharging:selected-vehicle"))).toBe(otherVehicleId);
});

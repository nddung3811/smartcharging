import { expect, test } from "@playwright/test";

const vehicleId = "22222222-2222-4222-8222-222222222222";

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

test("resident can record a fresh SoC observation on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.addInitScript(() => {
    sessionStorage.setItem("smart_city_ev_access_token", "soc-fixture-token");
    localStorage.setItem("smartcharging:selected-vehicle", "22222222-2222-4222-8222-222222222222");
    localStorage.setItem("smartcharging:location-denied", "1");
  });
  let currentSoc = 100;
  let submitted = null;
  const vehicle = () => ({
    id: vehicleId,
    vehicle_model_id: "model-1",
    license_plate: "30E-036.15",
    current_soc: currentSoc,
    soc_observed_at: "2026-09-01T01:00:00Z",
    soc_source: "charging_session",
    is_active: true,
    battery_capacity_kwh: 80,
    vehicle_model: { id: "model-1", display_name: "VinFast VF 8", max_dc_power_kw: 150 },
  });
  await page.route("**/api/v1/**", async (route) => {
    const endpoint = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") return json(route, { id: "user-1", email: "resident@example.com", full_name: "Minh", role: "resident" });
    if (endpoint === "/vehicles" && route.request().method() === "GET") return json(route, [vehicle()]);
    if (endpoint === "/vehicle-models") return json(route, [vehicle().vehicle_model]);
    if (endpoint === `/vehicles/${vehicleId}/soc`) {
      submitted = route.request().postDataJSON();
      currentSoc = submitted.current_soc;
      return json(route, vehicle());
    }
    if (endpoint === "/charging-sessions/mine" || endpoint === "/notifications") return json(route, []);
    return json(route, []);
  });

  await page.goto("/dashboard/vehicles");
  const trigger = page.getByRole("button", { name: "Cập nhật pin" });
  await expect(trigger).toBeVisible();
  expect((await trigger.boundingBox()).height).toBeGreaterThanOrEqual(44);
  await trigger.click();

  const input = page.getByLabel("Mức pin hiện tại (%)");
  await expect(input).toBeVisible();
  await input.fill("35");
  await page.getByRole("button", { name: "Xác nhận mức pin" }).click();

  await expect.poll(() => submitted).toEqual({ current_soc: 35 });
  await expect(input).toBeHidden();
  await expect(page.getByText("35%", { exact: true })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  expect(overflow).toBe(false);
});

import { expect, test } from "@playwright/test";

test.skip(
  process.env.NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM !== "true",
  "Charging request form is disabled by its build-time release flag.",
);

const model = { id: "model-1", display_name: "VinFast VF 7 Plus", max_dc_power_kw: 150 };
const createdVehicle = {
  id: "vehicle-created", vehicle_model_id: model.id, vehicle_model: model,
  current_soc: 18, battery_capacity_kwh: 75, max_charging_power_kw: 150,
};

async function installFixtures(page, { emptyGarage = false } = {}) {
  let hasVehicle = !emptyGarage;
  await page.addInitScript((selected) => {
    sessionStorage.setItem("smart_city_ev_access_token", "form-quickfix-token");
    localStorage.setItem("smartcharging:location-denied", "1");
    if (selected) localStorage.setItem("smartcharging:selected-vehicle", "vehicle-created");
  }, !emptyGarage);
  await page.route("https://api.mapbox.com/**", (route) => route.fulfill({ status: 204, body: "" }));
  await page.route("**/api/v1/**", (route) => {
    const endpoint = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") return route.fulfill({ json: { id: "resident-1", email: "resident@example.com", full_name: "Cư dân", role: "resident", max_search_radius_km: 10 } });
    if (endpoint === "/vehicles" && route.request().method() === "POST") {
      hasVehicle = true;
      return route.fulfill({ status: 201, json: createdVehicle });
    }
    if (endpoint === "/vehicles") return route.fulfill({ json: hasVehicle ? [createdVehicle] : [] });
    if (endpoint === "/vehicle-models") return route.fulfill({ json: [model] });
    if (endpoint === "/charging-requests") return route.fulfill({ json: [] });
    if (endpoint === "/station-discovery") return route.fulfill({ json: { items: [], next_cursor: null, has_more: false } });
    if (["/charging-sessions/mine", "/notifications"].includes(endpoint)) return route.fulfill({ json: [] });
    return route.fulfill({ json: [] });
  });
}

test("empty garage continues through vehicle creation back to the planning form", async ({ page }) => {
  await installFixtures(page, { emptyGarage: true });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: /Lập kế hoạch sạc/ }).click();
  await expect(page.getByText("Bạn chưa thêm xe")).toBeVisible();
  await expect(page.getByLabel("Xe")).toHaveCount(0);
  await page.getByRole("button", { name: "Thêm xe ngay" }).click();
  await expect(page).toHaveURL(/\/dashboard\/vehicles\?return_to=charging-request/);
  await expect(page.getByRole("heading", { name: "Chọn mẫu xe" })).toBeVisible();
  await page.getByRole("button", { name: "Lưu xe" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("dialog", { name: "Lập kế hoạch sạc" })).toBeVisible();
  await expect(page.getByLabel("Xe")).toHaveValue("vehicle-created");
});

test("modal traps focus, locks background scroll, closes with Escape, and restores trigger focus", async ({ page }) => {
  await installFixtures(page);
  await page.goto("/dashboard");
  const trigger = page.getByRole("button", { name: /Lập kế hoạch sạc/ });
  await trigger.click();
  const dialog = page.getByRole("dialog", { name: "Lập kế hoạch sạc" });
  const close = page.getByRole("button", { name: "Đóng biểu mẫu" });
  await expect(dialog).toBeVisible();
  await expect(close).toBeFocused();
  await expect(page.locator("body")).toHaveCSS("overflow", "hidden");
  await page.keyboard.press("Shift+Tab");
  await expect(dialog.locator(":focus")).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();

  await trigger.click();
  await page.locator(".request-form-backdrop").click({ position: { x: 5, y: 5 } });
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
});

test("planning trigger stays below the current-location control", async ({ page }) => {
  await installFixtures(page);
  await page.goto("/dashboard");

  const trigger = page.getByRole("button", { name: /Lập kế hoạch sạc/ });
  const locateButton = page.getByRole("button", { name: /Vị trí hiện tại/ });
  await expect(trigger).toBeVisible();
  await expect(locateButton).toBeVisible();

  const [triggerBox, locateBox] = await Promise.all([
    trigger.boundingBox(),
    locateButton.boundingBox(),
  ]);
  expect(triggerBox).not.toBeNull();
  expect(locateBox).not.toBeNull();
  expect(triggerBox.y).toBeGreaterThanOrEqual(locateBox.y + locateBox.height + 8);
});

test("chat assistant opens the shared planning form without duplicating business logic", async ({ page }) => {
  await installFixtures(page);
  await page.setViewportSize({ width: 390, height: 780 });
  await page.goto("/dashboard/charging");

  await page.getByRole("link", { name: "Trợ lý" }).click();
  const chat = page.getByRole("region", { name: "Trợ lý sạc SmartCharging" });
  const trigger = chat.getByRole("button", { name: /Lập kế hoạch sạc/ });
  await expect(trigger).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await trigger.click();

  const dialog = page.getByRole("dialog", { name: "Lập kế hoạch sạc" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByLabel("Xe")).toHaveValue("vehicle-created");
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
});

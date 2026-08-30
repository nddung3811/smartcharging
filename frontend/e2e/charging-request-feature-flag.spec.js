import path from "node:path";

import { expect, test } from "@playwright/test";

const enabled = process.env.NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM === "true";
const evidenceEnabled = process.env.M15_FEATURE_FLAG_SCREENSHOT === "1";
const evidenceDir = path.resolve(process.cwd(), "../docs/benchmarks/m15-feature-flag-screenshots");

test.skip(!evidenceEnabled, "Feature-flag screenshot evidence is opt-in.");
test.use({ viewport: { width: 1440, height: 900 } });

async function installDashboardFixtures(page) {
  await page.addInitScript(() => {
    sessionStorage.setItem("smart_city_ev_access_token", "feature-flag-e2e-token");
    localStorage.setItem("smartcharging:location-denied", "1");
    localStorage.setItem("smartcharging:selected-vehicle", "vehicle-flag");
  });
  await page.route("https://api.mapbox.com/**", (route) => {
    if (route.request().url().includes("/styles/v1/")) {
      return route.fulfill({ json: { version: 8, name: "Feature flag layout", sources: {}, layers: [] } });
    }
    return route.fulfill({ status: 204, body: "" });
  });
  await page.route("**/api/v1/**", (route) => {
    const endpoint = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") {
      return route.fulfill({ json: { id: "resident-flag", email: "resident@example.com", full_name: "Cư dân", role: "resident", max_search_radius_km: 10 } });
    }
    if (endpoint === "/vehicles") {
      return route.fulfill({ json: [{ id: "vehicle-flag", current_soc: 40, vehicle_model: { display_name: "VinFast VF 7 Plus" } }] });
    }
    if (endpoint === "/station-discovery") {
      return route.fulfill({ json: { items: [], next_cursor: null, has_more: false } });
    }
    return route.fulfill({ json: [] });
  });
}

test(`dashboard layout with charging request form flag ${enabled ? "enabled" : "disabled"}`, async ({ page }) => {
  await installDashboardFixtures(page);
  await page.goto("/dashboard");

  await expect(page.locator(".resident-map-canvas")).toBeVisible();
  await expect(page.locator(".resident-map-loading")).toHaveCount(0);
  const toggle = page.getByRole("button", { name: /Lập kế hoạch sạc/ });
  await expect(toggle).toHaveCount(enabled ? 1 : 0);

  await page.screenshot({
    path: path.join(evidenceDir, enabled ? "flag-enabled.png" : "flag-disabled.png"),
    fullPage: true,
  });

  if (enabled) {
    await toggle.click();
    await expect(page.getByRole("dialog", { name: "Lập kế hoạch sạc" })).toBeVisible();
  } else {
    await expect(page.getByRole("dialog", { name: "Lập kế hoạch sạc" })).toHaveCount(0);
  }
});

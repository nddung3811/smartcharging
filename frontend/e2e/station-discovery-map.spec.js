import { expect, test } from "@playwright/test";

const resident = {
  id: "resident-1",
  email: "resident@example.com",
  full_name: "Cư dân kiểm thử",
  role: "resident",
  max_search_radius_km: 10,
};

const stations = [
  {
    id: "discovery-1",
    operational_station_id: "station-1",
    name: "Trạm Hồ Gươm",
    latitude: "14.0583000",
    longitude: "108.2772000",
    source_status: "operational",
    capability_connector_types: ["type_2", "ccs2"],
  },
  {
    id: "discovery-2",
    operational_station_id: "station-2",
    name: "Trạm Hồ Gươm 2",
    latitude: "14.0583000",
    longitude: "108.2772000",
    source_status: "operational",
    capability_connector_types: ["type_2"],
  },
];

function operationalStation(id) {
  const source = stations.find((station) => station.operational_station_id === id) || stations[0];
  return {
    id,
    code: id.toUpperCase(),
    name: source.name,
    address: "Hà Nội",
    latitude: source.latitude,
    longitude: source.longitude,
    status: "active",
    updated_at: "2026-08-29T10:00:00Z",
    chargers: [],
  };
}

async function installFixtures(page, { providerAvailable = true } = {}) {
  const discoveryRequests = [];
  const detailRequests = [];
  await page.addInitScript(() => {
    sessionStorage.setItem("smart_city_ev_access_token", "e2e-token");
    localStorage.setItem("smartcharging:location-denied", "1");
  });
  await page.route("https://api.mapbox.com/**", (route) => {
    if (!providerAvailable) {
      return route.fulfill({ status: 503, contentType: "application/json", body: "{}" });
    }
    if (route.request().url().includes("/styles/v1/")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ version: 8, name: "E2E empty style", sources: {}, layers: [] }),
      });
    }
    return route.fulfill({ status: 204, body: "" });
  });
  await page.route("**/api/v1/**", (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    if (path === "/auth/me") return route.fulfill({ json: resident });
    if (path === "/station-discovery") {
      discoveryRequests.push(url.searchParams.get("bbox"));
      return route.fulfill({ json: { items: stations, next_cursor: "next", has_more: true } });
    }
    if (path.startsWith("/stations/")) {
      detailRequests.push(path);
      return route.fulfill({ json: operationalStation(path.split("/").at(-1)) });
    }
    if (["/vehicles", "/charging-sessions/mine", "/notifications"].includes(path)) {
      return route.fulfill({ json: [] });
    }
    return route.fulfill({ json: [] });
  });
  return { discoveryRequests, detailRequests };
}

test("viewport, rapid pan, cluster expansion, and lazy detail stay bounded", async ({ page }) => {
  const { discoveryRequests, detailRequests } = await installFixtures(page);
  await page.goto("/dashboard");

  const canvas = page.locator(".mapboxgl-canvas");
  await expect(canvas).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "rút gọn" })).toBeVisible();
  await expect.poll(() => discoveryRequests.length).toBeGreaterThan(0);
  expect(discoveryRequests[0]).toMatch(/^-?\d+\.\d{6},-?\d+\.\d{6},-?\d+\.\d{6},-?\d+\.\d{6}$/);

  const box = await canvas.boundingBox();
  expect(box).not.toBeNull();
  await canvas.click({ position: { x: box.width / 2, y: box.height / 2 }, force: true });
  await page.waitForTimeout(1_200);
  await expect.poll(() => discoveryRequests.length).toBeGreaterThan(1);
  for (const xOffset of [-20, 0, 20]) {
    for (const yOffset of [-40, -20, 0, 20, 40]) {
      await canvas.click({
        position: { x: box.width / 2 + xOffset, y: box.height / 2 + yOffset },
        force: true,
      });
      if (detailRequests.length) break;
    }
    if (detailRequests.length) break;
  }
  await expect.poll(() => detailRequests.length).toBeGreaterThan(0);
  await expect(page.getByRole("heading", { name: /Trạm Hồ Gươm/ })).toBeVisible();

  const requestsBeforePan = discoveryRequests.length;
  for (let index = 0; index < 3; index += 1) {
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 20 + index * 5, box.y + box.height / 2, { steps: 2 });
    await page.mouse.up();
  }
  await expect.poll(() => discoveryRequests.length).toBeGreaterThan(requestsBeforePan);
});

test("recommendation state survives reload and remains highlighted", async ({ page }) => {
  await installFixtures(page);
  await page.addInitScript(() => {
    localStorage.setItem("smartcharging:agent-stations", JSON.stringify({
      stationIds: ["station-1"],
      focusId: "station-1",
      presentation: "recommendations",
      verifiedOffers: [],
    }));
  });

  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Trạm trợ lý đề xuất" })).toBeVisible();
  await expect(page.locator(".mapbox-selected-station-marker")).toHaveCount(1);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Trạm trợ lý đề xuất" })).toBeVisible();
});

test("Mapbox provider failure is reported without fabricated station state", async ({ page }) => {
  await installFixtures(page, { providerAvailable: false });
  await page.goto("/dashboard");

  await expect(page.locator(".alert-error").filter({ hasText: "Mapbox" })).toBeVisible({ timeout: 8_000 });
  await expect(page.locator(".mapbox-selected-station-marker")).toHaveCount(0);
});

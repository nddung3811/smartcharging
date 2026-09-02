import { expect, test } from "@playwright/test";

const resident = {
  id: "resident-mobile-map",
  email: "resident@example.com",
  full_name: "Duy",
  role: "resident",
  max_search_radius_km: 10,
};

const stations = [
  {
    id: "discovery-dc",
    operational_station_id: "station-dc",
    name: "Trạm Hàn Thuyên",
    address: "Hai Bà Trưng, Hà Nội",
    latitude: "21.0180",
    longitude: "105.8540",
    source_status: "operational",
    capability_connector_types: ["ccs2"],
  },
  {
    id: "discovery-ac",
    operational_station_id: "station-ac",
    name: "Trạm Trúc Bạch",
    address: "Ba Đình, Hà Nội",
    latitude: "21.0450",
    longitude: "105.8380",
    source_status: "operational",
    capability_connector_types: ["type_2"],
  },
];

async function installFixtures(page, context) {
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 21.01, longitude: 105.84 });
  await page.addInitScript(() => {
    sessionStorage.setItem("smart_city_ev_access_token", "station-mobile-token");
    localStorage.setItem("smartcharging:location-denied", "1");
  });
  await page.route("https://api.mapbox.com/**", (route) => {
    if (route.request().url().includes("/directions/v5/")) {
      return route.fulfill({
        json: {
          routes: [{
            distance: 2600,
            duration: 540,
            geometry: { type: "LineString", coordinates: [[105.84, 21.01], [105.847, 21.014], [105.854, 21.018]] },
          }],
        },
      });
    }
    if (route.request().url().includes("/styles/v1/")) {
      return route.fulfill({ json: { version: 8, name: "Mobile station fixture", glyphs: "mapbox://fonts/mapbox/{fontstack}/{range}.pbf", sources: {}, layers: [] } });
    }
    return route.fulfill({ status: 204, body: "" });
  });
  await page.route("**/api/v1/**", (route) => {
    const url = new URL(route.request().url());
    const endpoint = url.pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") return route.fulfill({ json: resident });
    if (endpoint === "/station-discovery") return route.fulfill({ json: { items: stations, next_cursor: null, has_more: false } });
    if (endpoint === "/station-discovery/discovery-dc/route") return route.fulfill({ json: { route_distance_km: 2.6, route_duration_minutes: 9, route_source: "mapbox" } });
    if (["/vehicles", "/charging-sessions/mine", "/notifications"].includes(endpoint)) return route.fulfill({ json: [] });
    return route.fulfill({ json: [] });
  });
}

test("station map remains usable from 320px through 430px", async ({ page, context }) => {
  await installFixtures(page, context);

  for (const width of [320, 360, 375, 390, 430]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/dashboard");

    await expect(page.getByPlaceholder("Tìm vị trí, trạm sạc...")).toBeVisible();
    await expect(page.getByRole("button", { name: "Tất cả" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Điều hướng chính trên di động" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Mở rộng danh sách trạm" })).toBeVisible();
    await expect(page.locator(".mapbox-map")).toHaveAttribute("data-station-renderer", "clustered-layers");
    await expect(page.locator(".mapbox-map")).toHaveAttribute("data-cluster-counts-visible", "true");
    await expect(page.locator(".mapbox-map")).toHaveAttribute("data-station-feature-count", "2");
    await page.getByRole("button", { name: "Mở rộng danh sách trạm" }).click();
    await expect(page.getByText("Trạm Hàn Thuyên", { exact: true })).toBeVisible();
    const metrics = await page.evaluate(() => ({
      pageWidth: document.documentElement.scrollWidth,
      viewportWidth: document.documentElement.clientWidth,
      headerBottom: document.querySelector(".mobile-header")?.getBoundingClientRect().bottom,
      controlsTop: document.querySelector(".mobile-station-controls")?.getBoundingClientRect().top,
      controlsBottom: document.querySelector(".mobile-station-controls")?.getBoundingClientRect().bottom,
      mapTop: document.querySelector(".mapbox-map")?.getBoundingClientRect().top,
      mapHeight: document.querySelector(".mapbox-map")?.getBoundingClientRect().height,
      sheetBottom: document.querySelector(".mobile-station-sheet")?.getBoundingClientRect().bottom,
      navTop: document.querySelector(".mobile-bottom-nav")?.getBoundingClientRect().top,
    }));
    expect(metrics.pageWidth).toBe(metrics.viewportWidth);
    expect(Math.abs(metrics.controlsTop - metrics.headerBottom)).toBeLessThanOrEqual(1);
    expect(Math.abs(metrics.mapTop - metrics.controlsBottom)).toBeLessThanOrEqual(1);
    expect(metrics.mapHeight).toBeGreaterThan(500);
    expect(metrics.sheetBottom).toBeLessThanOrEqual(metrics.navTop + 1);

    const directionsButton = page.getByRole("button", { name: "Chỉ đường đến Trạm Hàn Thuyên" });
    await directionsButton.click();
    await expect(page.getByRole("button", { name: "Đóng chi tiết trạm" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Mở rộng danh sách trạm" })).toHaveAttribute("aria-expanded", "false");
    const detailMetrics = await page.evaluate(() => {
      const map = document.querySelector(".mapbox-map")?.getBoundingClientRect();
      const detail = document.querySelector(".station-detail-popup")?.getBoundingClientRect();
      return {
        visibleMapHeight: detail && map ? detail.top - map.top : 0,
        mapHeight: map?.height || 0,
      };
    });
    expect(detailMetrics.visibleMapHeight).toBeGreaterThan(detailMetrics.mapHeight * 0.45);
    const detailSheet = page.locator(".station-detail-popup");
    const detailHandle = page.getByRole("button", { name: "Thu gọn chi tiết trạm" });
    await detailHandle.dispatchEvent("touchstart", { touches: [{ clientY: 400 }] });
    await detailHandle.dispatchEvent("touchend", { changedTouches: [{ clientY: 500 }] });
    await expect(detailSheet).toHaveClass(/detail-collapsed/);
    const collapsedHandle = page.getByRole("button", { name: "Hiện chi tiết trạm" });
    await collapsedHandle.dispatchEvent("touchstart", { touches: [{ clientY: 500 }] });
    await collapsedHandle.dispatchEvent("touchend", { changedTouches: [{ clientY: 400 }] });
    await expect(detailSheet).not.toHaveClass(/detail-collapsed/);
    await expect(page.locator(".mapbox-map")).toHaveAttribute("data-route-status", "ready");
    await expect(page.locator(".mapbox-map")).toHaveAttribute("data-route-visible", "true");
    await page.getByRole("button", { name: "Đóng chi tiết trạm" }).click();
  }
});

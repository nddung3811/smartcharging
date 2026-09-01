import { expect, test } from "@playwright/test";

const stationId = "11111111-1111-4111-8111-111111111111";
const vehicleId = "22222222-2222-4222-8222-222222222222";
const requestId = "33333333-3333-4333-8333-333333333333";
const resident = { id: "user-1", email: "minh@example.com", full_name: "Nguyễn Minh", role: "resident" };
const vehicle = {
  id: vehicleId, license_plate: "30E-036.15", current_soc: 68,
  vehicle_model: { display_name: "VinFast VF 8", battery_capacity_kwh: 80, energy_consumption_kwh_per_100_km: 20 },
};
const secondaryVehicle = {
  ...vehicle,
  id: "22222222-2222-4222-8222-222222222223",
  license_plate: "30E-036.16",
  vehicle_model: { ...vehicle.vehicle_model, display_name: "VinFast VF 7" },
};
const station = {
  id: stationId, name: "Trạm Hồ Gươm", address: "Hoàn Kiếm, Hà Nội",
  route_distance_km: 2.4, route_duration_minutes: 8,
  chargers: [{ id: "charger-1", connectors: [{ id: "connector-1", status: "available", max_power_kw: 60 }] }],
};
const upcomingSchedules = [{
  id: "schedule-1", request_id: requestId, station_id: stationId, status: "confirmed",
  planned_start_time: "2026-09-02T03:30:00Z", expected_final_soc: 90,
}];

function fulfill(route, body) {
  return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
}

async function installHome(page, { sessions = [], schedules = upcomingSchedules } = {}) {
  await page.addInitScript(({ selectedVehicle }) => {
    sessionStorage.setItem("smart_city_ev_access_token", "home-fixture-token");
    localStorage.setItem("smartcharging:selected-vehicle", selectedVehicle);
    localStorage.setItem("smartcharging:last-location", JSON.stringify({ latitude: 21.028, longitude: 105.852 }));
  }, { selectedVehicle: vehicleId });
  await page.route("**/api/v1/**", (route) => {
    const endpoint = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") return fulfill(route, resident);
    if (endpoint === "/vehicles") return fulfill(route, [secondaryVehicle, vehicle]);
    if (endpoint === "/charging-sessions/mine") return fulfill(route, sessions);
    if (endpoint === "/charging-sessions/mine/history") return fulfill(route, [{
      id: "history-1", delivered_energy_kwh: 34.6, actual_cost: 180000,
      started_at: "2026-08-30T08:00:00Z", ended_at: "2026-08-30T10:00:00Z",
    }]);
    if (endpoint === "/charging-requests") return fulfill(route, [{ id: requestId, vehicle_id: vehicleId }]);
    if (endpoint === "/charging-schedules/mine") return fulfill(route, schedules);
    if (endpoint === "/stations/nearby") return fulfill(route, [station, { ...station, id: "station-2", name: "Trạm sạc Vincom Mega Mall Smart City Tây Hồ", route_distance_km: 4.1 }]);
    if (endpoint === `/stations/${stationId}`) return fulfill(route, station);
    if (endpoint === "/notifications") return fulfill(route, [{ id: "notice-1", is_read: false, popup_shown_at: "2026-09-01T00:00:00Z" }]);
    if (endpoint === "/conversations") return fulfill(route, []);
    return fulfill(route, []);
  });
}

async function readNearbyLayout(page) {
  await page.evaluate(() => {
    window.dispatchEvent(new CustomEvent("smartcharging:location-updated", {
      detail: { latitude: 21.028, longitude: 105.852 },
    }));
  });
  await expect(page.locator("[aria-labelledby='home-nearby-title'] .home-station-card")).toHaveCount(2);
  return page.evaluate(() => {
    const section = document.querySelector("[aria-labelledby='home-nearby-title']");
    const heading = section.querySelector("#home-nearby-title");
    const mapLink = section.querySelector(".home-section-head > a");
    const list = section.querySelector(".home-station-list");
    const cards = [...section.querySelectorAll(".home-station-card")];
    const names = cards.map((card) => card.querySelector(".home-station-name"));
    const textBottom = (element) => {
      const range = document.createRange();
      range.selectNodeContents(element);
      return range.getBoundingClientRect().bottom;
    };
    return {
      baselineDelta: Math.abs(textBottom(heading) - textBottom(mapLink)),
      cardHeights: cards.map((card) => Math.round(card.getBoundingClientRect().height)),
      routeTops: cards.map((card) => Math.round(card.querySelector(".home-station-route").getBoundingClientRect().top)),
      capacityTops: cards.map((card) => Math.round(card.querySelector(".home-station-capacity").getBoundingClientRect().top)),
      iconWidth: Math.round(cards[0].querySelector(".home-station-pin").getBoundingClientRect().width),
      nameStyles: names.map((name) => ({
        overflow: getComputedStyle(name).overflow,
        textOverflow: getComputedStyle(name).textOverflow,
        whiteSpace: getComputedStyle(name).whiteSpace,
      })),
      longNameIsTruncated: names[1].scrollWidth > names[1].clientWidth,
      listScrolls: list.scrollWidth > list.clientWidth,
      snapType: getComputedStyle(list).scrollSnapType,
      gap: Number.parseFloat(getComputedStyle(list).columnGap),
    };
  });
}

function expectNearbyLayout(nearbyLayout) {
  expect(nearbyLayout.baselineDelta).toBeLessThanOrEqual(2);
  expect(new Set(nearbyLayout.cardHeights).size).toBe(1);
  expect(new Set(nearbyLayout.routeTops).size).toBe(1);
  expect(new Set(nearbyLayout.capacityTops).size).toBe(1);
  expect(nearbyLayout.iconWidth).toBeLessThan(40);
  expect(nearbyLayout.nameStyles).toEqual(expect.arrayContaining([
    { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" },
  ]));
  expect(nearbyLayout.longNameIsTruncated).toBe(true);
  expect(nearbyLayout.listScrolls).toBe(true);
  expect(nearbyLayout.snapType).toContain("x");
  expect(nearbyLayout.gap).toBeGreaterThanOrEqual(12);
}

test.describe("Resident Home mobile", () => {
  test.skip(({ browserName }) => browserName !== "chromium", "Chromium responsive validation");

  for (const width of [320, 360, 375, 390, 430]) {
    test(`fits ${width}px and keeps the required navigation`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await installHome(page, { schedules: [] });
      await page.goto("/dashboard/home");

      const headline = page.getByRole("heading", { name: "Hôm nay bạn muốn đi đâu?" });
      await expect(headline).toBeVisible();
      const headlineMetrics = await headline.evaluate((element) => {
        const style = getComputedStyle(element);
        const lineHeight = Number.parseFloat(style.lineHeight);
        return {
          lines: Math.round(element.getBoundingClientRect().height / lineHeight),
          overflows: element.scrollWidth > element.clientWidth,
        };
      });
      expect(headlineMetrics).toEqual({ lines: 1, overflows: false });
      await expect(page.getByRole("heading", { name: "VinFast VF 8" })).toBeVisible();
      const vehicleSection = page.getByRole("region", { name: "XE CỦA TÔI" });
      await expect(vehicleSection.getByText("Mặc định")).toBeVisible();
      await expect(vehicleSection.getByText("VinFast VF 7")).toHaveCount(0);
      await expect(vehicleSection.getByRole("link", { name: "Xem tất cả" })).toHaveAttribute("href", "/dashboard/vehicles");
      await expect(vehicleSection.locator(".home-vehicle-card").getByRole("link")).toHaveCount(0);
      await expect(page.getByRole("heading", { name: "Lịch sạc tiếp theo" })).toBeVisible();
      const chargeSection = page.getByRole("region", { name: "Lịch sạc tiếp theo" });
      await expect(chargeSection.getByText("SẠC XE")).toBeVisible();
      await expect(chargeSection.getByText("Chưa có lịch sạc")).toBeVisible();
      await expect(chargeSection.locator(".home-empty-charge-icon")).toBeVisible();

      const vehicleLayout = await vehicleSection.evaluate((element) => {
        const card = element.querySelector(".home-vehicle-card");
        const name = card.querySelector("h2").getBoundingClientRect();
        const image = card.querySelector("img").getBoundingClientRect();
        const metrics = card.querySelector(".home-vehicle-metrics").getBoundingClientRect();
        return {
          nameLeft: Math.round(name.left),
          nameBottom: Math.round(name.bottom),
          imageLeft: Math.round(image.left),
          imageBottom: Math.round(image.bottom),
          metricsTop: Math.round(metrics.top),
          overflows: card.scrollWidth > card.clientWidth,
        };
      });
      expect(vehicleLayout.nameLeft).toBeLessThan(vehicleLayout.imageLeft);
      expect(vehicleLayout.metricsTop).toBeGreaterThanOrEqual(Math.max(vehicleLayout.nameBottom, vehicleLayout.imageBottom));
      expect(vehicleLayout.overflows).toBe(false);
      const nav = page.getByRole("navigation", { name: "Điều hướng chính trên di động" });
      await expect(nav.getByRole("link")).toHaveCount(5);
      await expect(nav.getByRole("link").allTextContents()).resolves.toEqual(["Trang chủ", "Trạm", "Trợ lý", "Sạc", "Hồ sơ"]);
      await expect(nav.getByText("Thông báo")).toHaveCount(0);
      await expect(page.getByRole("link", { name: /Thông báo, 1 chưa đọc/ })).toBeVisible();
      await expect(page.locator(".chat-fab")).toBeHidden();

      const assistantStyle = await nav.getByRole("link", { name: "Trợ lý" }).evaluate((element) => {
        const style = getComputedStyle(element);
        return { background: style.backgroundColor, color: style.color, radius: style.borderRadius };
      });
      expect(assistantStyle).toEqual({ background: "rgb(23, 98, 61)", color: "rgb(255, 255, 255)", radius: "20px" });
      expectNearbyLayout(await readNearbyLayout(page));

      const metrics = await page.evaluate(() => ({
        viewport: document.documentElement.clientWidth,
        scroll: document.documentElement.scrollWidth,
        navBottom: Math.round(document.querySelector(".mobile-bottom-nav").getBoundingClientRect().bottom),
        height: window.innerHeight,
      }));
      expect(metrics.scroll).toBe(metrics.viewport);
      expect(Math.abs(metrics.height - metrics.navBottom)).toBeLessThanOrEqual(1);

      const assistantSection = page.getByRole("region", { name: "GỢI Ý TỪ TRỢ LÝ" });
      await assistantSection.evaluate((element) => {
        const navTop = document.querySelector(".mobile-bottom-nav").getBoundingClientRect().top;
        const rect = element.getBoundingClientRect();
        const target = window.scrollY + rect.top - Math.max(0, (navTop - rect.height) / 2);
        window.scrollTo({ top: target, behavior: "instant" });
      });
      const assistantVisibility = await page.evaluate(() => ({
        top: Math.round(document.querySelector("[aria-labelledby='home-assistant-title']").getBoundingClientRect().top),
        bottom: Math.round(document.querySelector("[aria-labelledby='home-assistant-title']").getBoundingClientRect().bottom),
        navTop: Math.round(document.querySelector(".mobile-bottom-nav").getBoundingClientRect().top),
      }));
      expect(assistantVisibility.top).toBeGreaterThanOrEqual(0);
      expect(assistantVisibility.bottom).toBeLessThanOrEqual(assistantVisibility.navTop);
    });
  }

  test("assistant tab opens the existing assistant without navigation", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await installHome(page);
    await page.goto("/dashboard/home");
    await page.getByRole("link", { name: "Trợ lý" }).click();
    await expect(page.locator(".chat-widget")).toBeVisible();
    await expect(page.getByRole("link", { name: "Trợ lý" })).toHaveCSS("background-color", "rgb(23, 98, 61)");
    await expect(page.getByRole("link", { name: "Trợ lý" })).toHaveCSS("color", "rgb(255, 255, 255)");
    await expect(page).toHaveURL(/\/dashboard\/home$/);
  });

  for (const width of [320, 360, 375, 390, 430]) {
    test(`keeps the same one-default-vehicle section while charging at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await installHome(page, { sessions: [{
        id: "session-active",
        vehicle_id: secondaryVehicle.id,
        station_id: stationId,
        status: "charging",
        current_soc: 73,
        current_power_kw: 60,
        remaining_minutes: 24,
      }] });
      await page.goto("/dashboard/home");

      await expect(page.getByRole("heading", { name: "1 phiên đang sạc" })).toBeVisible();
      const chargingSection = page.getByRole("region", { name: /1 phiên đang sạc/ });
      await expect(chargingSection.getByText("VinFast VF 7")).toBeVisible();
      await expect(chargingSection.getByText("Trạm Hồ Gươm")).toBeVisible();
      await expect(chargingSection.getByText("60 kW")).toBeVisible();
      await expect(chargingSection.getByText("Còn 24 phút")).toBeVisible();
      await expect(chargingSection.getByText(station.address)).toHaveCount(0);
      await expect(chargingSection.getByRole("link", { name: /Xem tất cả phiên sạc/ })).toHaveAttribute("href", "/dashboard/charging");
      await expect(chargingSection.getByRole("progressbar", { name: "Mức pin VinFast VF 7" })).toHaveAttribute("aria-valuenow", "73");
      const vehicleSection = page.getByRole("region", { name: "XE CỦA TÔI" });
      await expect(vehicleSection.getByText("Mặc định")).toBeVisible();
      await expect(vehicleSection.getByRole("heading", { name: "VinFast VF 8" })).toBeVisible();
      await expect(vehicleSection.getByText("VinFast VF 7")).toHaveCount(0);

      const layout = await page.evaluate(() => {
        const order = [
          document.querySelector("[aria-labelledby='home-charge-title']"),
          document.querySelector("[aria-labelledby='home-vehicle-title']"),
          document.querySelector("[aria-labelledby='home-assistant-title']"),
          document.querySelector("[aria-labelledby='home-nearby-title']"),
        ].map((element) => Math.round(element.getBoundingClientRect().top));
        return {
          order,
          viewport: document.documentElement.clientWidth,
          scroll: document.documentElement.scrollWidth,
        };
      });
      expect(layout.order).toEqual([...layout.order].sort((left, right) => left - right));
      expect(layout.scroll).toBe(layout.viewport);

      if (width === 390) {
        const assistantSection = page.getByRole("region", { name: "GỢI Ý TỪ TRỢ LÝ" });
        await assistantSection.evaluate((element) => {
          const navTop = document.querySelector(".mobile-bottom-nav").getBoundingClientRect().top;
          const rect = element.getBoundingClientRect();
          const target = window.scrollY + rect.top - Math.max(0, (navTop - rect.height) / 2);
          window.scrollTo({ top: target, behavior: "instant" });
        });
        const visibility = await page.evaluate(() => ({
          assistantTop: Math.round(document.querySelector("[aria-labelledby='home-assistant-title']").getBoundingClientRect().top),
          assistantBottom: Math.round(document.querySelector("[aria-labelledby='home-assistant-title']").getBoundingClientRect().bottom),
          navTop: Math.round(document.querySelector(".mobile-bottom-nav").getBoundingClientRect().top),
        }));
        expect(visibility.assistantTop).toBeGreaterThanOrEqual(0);
        expect(visibility.assistantBottom).toBeLessThanOrEqual(visibility.navTop);
      }
    });
  }
});

test("desktop shell remains available", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await installHome(page);
  await page.goto("/dashboard/home");
  await expect(page.locator(".sidebar")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Điều hướng chính trên di động" })).toBeHidden();
  await expect(page.getByRole("heading", { name: "Hôm nay bạn muốn đi đâu?" })).toBeVisible();
});

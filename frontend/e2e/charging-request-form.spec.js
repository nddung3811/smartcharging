import { expect, test } from "@playwright/test";

test.skip(
  process.env.NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM !== "true",
  "Charging request form is disabled by its build-time release flag.",
);

const vehicle = {
  id: "33333333-3333-4333-8333-333333333333",
  current_soc: 18,
  vehicle_model: { display_name: "VinFast VF 7 Plus" },
};
const request = {
  id: "44444444-4444-4444-8444-444444444444",
  status: "pending",
  departure_time: "2099-08-31T10:00:00Z",
};
const offer = {
  id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  station_id: "11111111-1111-4111-8111-111111111111",
};

async function installFormFixtures(page) {
  let durableRequests = [];
  let createdPayload = null;
  await page.addInitScript(() => {
    sessionStorage.setItem("smart_city_ev_access_token", "form-e2e-token");
    localStorage.setItem("smartcharging:location-denied", "1");
  });
  await page.route("https://api.mapbox.com/**", (route) => {
    if (route.request().url().includes("/search/geocode/")) {
      return route.fulfill({ json: { features: [{ geometry: { coordinates: [105.848, 20.985] }, properties: { full_address: "Hoàng Mai, Hà Nội" } }] } });
    }
    if (route.request().url().includes("/styles/v1/")) {
      return route.fulfill({ json: { version: 8, name: "Form E2E", sources: {}, layers: [] } });
    }
    return route.fulfill({ status: 204, body: "" });
  });
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    if (path === "/auth/me") return route.fulfill({ json: { id: "resident-1", email: "resident@example.com", full_name: "Cư dân", role: "resident", max_search_radius_km: 10 } });
    if (path === "/vehicles") return route.fulfill({ json: [vehicle] });
    if (path === "/charging-requests" && route.request().method() === "GET") return route.fulfill({ json: durableRequests });
    if (path === "/charging-requests" && route.request().method() === "POST") {
      createdPayload = route.request().postDataJSON();
      durableRequests = [request];
      return route.fulfill({ status: 201, json: request });
    }
    if (path === `/verified-decisions/requests/${request.id}/recommend`) {
      return route.fulfill({ json: { request_id: request.id, verdict: "feasible", grounded_message: "Có phương án", offers: [offer] } });
    }
    if (path === `/stations/${offer.station_id}`) return route.fulfill({ json: {
      id: offer.station_id,
      name: "Trạm Hoàng Mai",
      address: "Hoàng Mai, Hà Nội",
      latitude: "20.985",
      longitude: "105.848",
      status: "active",
      updated_at: "2099-08-31T09:00:00Z",
      chargers: [],
    } });
    if (path === "/station-discovery") return route.fulfill({ json: { items: [], next_cursor: null, has_more: false } });
    if (["/charging-sessions/mine", "/notifications"].includes(path)) return route.fulfill({ json: [] });
    return route.fulfill({ json: [] });
  });
  return { getCreatedPayload: () => createdPayload };
}

test("form creates a durable canonical request and opens recommendations", async ({ page }) => {
  const evidence = await installFormFixtures(page);
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Sử dụng xe này" }).click();
  await page.getByRole("button", { name: /Lập kế hoạch sạc/ }).click();
  await page.getByLabel("Hoàn tất trước").fill("2099-08-31T17:30");
  await page.getByLabel("Hoặc nhập địa chỉ/khu vực").fill("quanh Hoàng Mai");
  await page.getByRole("button", { name: "Tìm", exact: true }).click();
  await expect(page.getByText("Hoàng Mai, Hà Nội")).toBeVisible();
  await page.getByRole("button", { name: "Dùng địa điểm này" }).click();
  await page.getByRole("button", { name: "Tìm phương án" }).click();
  await expect(page.getByRole("heading", { name: "Trạm trợ lý đề xuất" })).toBeVisible();
  expect(evidence.getCreatedPayload()).toMatchObject({
    vehicle_id: vehicle.id,
    current_soc: 18,
    target_soc: 80,
    source: "form",
  });

  await page.reload();
  await page.getByRole("button", { name: /Lập kế hoạch sạc/ }).click();
  await expect(page.getByText(/Yêu cầu gần nhất:/)).toContainText("Đang chờ");
});

import path from "node:path";

import { expect, test } from "@playwright/test";

const evidenceDir = path.resolve(process.cwd(), "../docs/benchmarks/m15-screenshots");
const now = "2026-08-30T10:00:00Z";
const stationId = "11111111-1111-4111-8111-111111111111";
const discoveryId = "22222222-2222-4222-8222-222222222222";
const vehicleId = "33333333-3333-4333-8333-333333333333";
const requestId = "44444444-4444-4444-8444-444444444444";
const cleanMapScreenshot = { fullPage: true, style: ".resident-map-error { display: none !important; }" };

const resident = {
  id: "55555555-5555-4555-8555-555555555555",
  email: "resident@example.com",
  full_name: "Nguyễn Minh Anh",
  role: "resident",
  max_search_radius_km: 10,
};
const operator = { ...resident, id: "66666666-6666-4666-8666-666666666666", role: "operator", full_name: "Điều hành viên" };
const vehicle = {
  id: vehicleId,
  vehicle_model_id: "77777777-7777-4777-8777-777777777777",
  license_plate: "30E-036.15",
  current_soc: 18,
  battery_capacity_kwh: 75.3,
  vehicle_model: { display_name: "VinFast VF 7 Plus", max_dc_power_kw: 150 },
};
const discovery = {
  id: discoveryId,
  operational_station_id: stationId,
  name: "Trạm Hoàng Mai",
  address: "Hoàng Mai, Hà Nội",
  latitude: "20.9850000",
  longitude: "105.8500000",
  source_status: "operational",
  capability_connector_types: ["type_2", "ccs2"],
};
const station = {
  id: stationId,
  code: "HM-M15",
  name: discovery.name,
  address: discovery.address,
  latitude: discovery.latitude,
  longitude: discovery.longitude,
  status: "active",
  updated_at: now,
  chargers: [{
    id: "88888888-8888-4888-8888-888888888888",
    code: "HM-M15-DC",
    name: "Bộ sạc DC 60 kW",
    connectors: [{ id: "99999999-9999-4999-8999-999999999999", connector_number: 1, connector_type: "ccs2", max_power_kw: 60, status: "available" }],
  }],
};
const offer = {
  id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  station_id: stationId,
  charger_id: station.chargers[0].id,
  connector_id: station.chargers[0].connectors[0].id,
  charger_code: station.chargers[0].code,
  connector_number: 1,
  route_distance_km: 4.2,
  route_duration_minutes: 14,
  travel_minutes: 14,
  routing_source: "mapbox",
  user_energy_fee: 128000,
  expected_final_soc: 80,
  requested_target_soc: 80,
  charging_start_at: "2026-08-30T10:30:00Z",
  completion_at: "2026-08-30T11:45:00Z",
  verification_status: "verified",
  evidence_refs: ["network-snapshot:m15"],
  canonical_rank: 1,
  economic_rank: 1,
  is_partial_fulfillment: false,
};

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

async function installMapbox(page, available = true) {
  await page.route("https://api.mapbox.com/**", (route) => {
    if (!available) return route.fulfill({ status: 503, contentType: "application/json", body: "{}" });
    if (route.request().url().includes("/styles/v1/")) {
      return json(route, { version: 8, name: "M15 evidence style", sources: {}, layers: [] });
    }
    return route.fulfill({ status: 204, body: "" });
  });
}

async function installResident(page, { recommendations = false, charging = false, mapAvailable = true } = {}) {
  await page.addInitScript(({ recommendation }) => {
    sessionStorage.setItem("smart_city_ev_access_token", "m15-fixture-token");
    localStorage.setItem("smartcharging:selected-vehicle", "33333333-3333-4333-8333-333333333333");
    localStorage.setItem("smartcharging:location-denied", "1");
    if (recommendation) localStorage.setItem("smartcharging:agent-stations", JSON.stringify(recommendation));
  }, { recommendation: recommendations ? { stationIds: [stationId], focusId: stationId, presentation: "recommendations", verifiedOffers: [offer], conversationId: null } : null });
  await installMapbox(page, mapAvailable);
  await page.route("**/api/v1/**", (route) => {
    const url = new URL(route.request().url());
    const endpoint = url.pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") return json(route, resident);
    if (endpoint === "/vehicles") return json(route, [vehicle]);
    if (endpoint === "/station-discovery") return json(route, { items: [discovery], next_cursor: null, has_more: false });
    if (endpoint === `/stations/${stationId}`) return json(route, station);
    if (endpoint === "/stations/nearby") return json(route, []);
    if (endpoint === "/conversations") return json(route, []);
    if (endpoint === "/notifications") return json(route, []);
    if (endpoint.includes("/popup-shown")) return json(route, { claimed: false });
    if (endpoint === "/charging-sessions/mine/history") return json(route, []);
    if (endpoint === "/charging-sessions/mine") return json(route, charging ? [{
      id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
      vehicle_id: vehicleId,
      station_id: stationId,
      charger_id: station.chargers[0].id,
      connector_id: station.chargers[0].connectors[0].id,
      status: "starting",
      current_soc: 18,
      target_soc: 80,
      current_power_kw: 0,
      delivered_energy_kwh: 0,
      plugged_at: null,
    }] : []);
    if (endpoint === "/charging-schedules/mine") return json(route, charging ? [{
      id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
      status: "confirmed",
      arrival_due_at: "2026-08-30T10:20:00Z",
      hold_until: "2026-08-30T10:35:00Z",
      planned_start_time: "2026-08-30T10:30:00Z",
      planned_end_time: "2026-08-30T11:45:00Z",
      expected_energy_kwh: 46.7,
      expected_final_soc: 80,
      expected_cost: 128000,
    }] : []);
    if (endpoint.endsWith("/summary")) return json(route, { estimated_current_total: 0, estimated_completion_at: "2026-08-30T11:45:00Z" });
    return json(route, []);
  });
}

async function hideEmptyStyleWarning(page) {
  await page.waitForTimeout(500);
  await page.addStyleTag({ content: ".resident-map-error { display: none !important; }" });
  await page.locator(".resident-map-error").evaluateAll((elements) => {
    for (const element of elements) element.remove();
  });
}

test("capture Driver request, recommendation, detail, and reservation", async ({ page }) => {
  test.skip(Boolean(test.info().project.use.isMobile), "Desktop screenshot evidence only.");
  await installResident(page);
  await page.goto("/dashboard");
  await hideEmptyStyleWarning(page);
  await page.getByRole("button", { name: "Mở trợ lý sạc" }).click();
  await page.getByPlaceholder("Nhập yêu cầu sạc…").fill("Xe VF 7 Plus pin 18%, trước 5 rưỡi chiều nay, quanh Hoàng Mai");
  await hideEmptyStyleWarning(page);
  await page.screenshot({ path: path.join(evidenceDir, "01-driver-request.png"), ...cleanMapScreenshot });

  await installResident(page, { recommendations: true });
  await page.goto("/dashboard");
  await hideEmptyStyleWarning(page);
  await expect(page.getByRole("heading", { name: "Trạm trợ lý đề xuất" })).toBeVisible();
  await hideEmptyStyleWarning(page);
  await page.screenshot({ path: path.join(evidenceDir, "02-recommendation-overlay.png"), ...cleanMapScreenshot });
  await expect(page.getByRole("heading", { name: station.name })).toBeVisible();
  await hideEmptyStyleWarning(page);
  await page.screenshot({ path: path.join(evidenceDir, "03-station-detail-map.png"), ...cleanMapScreenshot });

  await installResident(page, { charging: true });
  await page.goto("/dashboard/charging");
  await expect(page.getByText("Đã xác nhận · chưa cắm sạc")).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, "04-reservation-session.png"), fullPage: true });
});

test("capture Operator evidence and provider failure", async ({ page }) => {
  test.skip(Boolean(test.info().project.use.isMobile), "Desktop screenshot evidence only.");
  await page.addInitScript(() => sessionStorage.setItem("smart_city_ev_access_token", "m15-operator-fixture"));
  await page.route("**/api/v1/**", (route) => {
    const endpoint = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") return json(route, operator);
    if (endpoint === "/station-discovery/summary") return json(route, { total: 19181, operational_projection_count: 19181, capability_counts: { ac_only: 13174, dc: 3541, mixed: 2309, missing_power_fallback: 157 } });
    if (endpoint === "/charging-sessions/active") return json(route, []);
    if (endpoint === "/charging-schedules") return json(route, [{ id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd", status: "confirmed", expected_cost: 128000, optimization_method: "verified_m3", optimization_reason: { economics: { operator_energy_cost: 96000 } } }]);
    if (endpoint === "/optimization-runs") return json(route, [{ id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee", request_id: requestId, trigger_reason: "resident_request", status: "succeeded", duration_ms: 52, result_summary: { candidate_count: 24, verified_offer_count: 3, expected_waiting_minutes: 4 } }]);
    return json(route, []);
  });
  await page.goto("/operator");
  await expect(page.getByRole("heading", { name: "Trung tâm điều hành" })).toBeVisible();
  await expect(page.getByText("24 ứng viên · 3 phương án xác minh")).toBeVisible();
  await page.screenshot({ path: path.join(evidenceDir, "05-operator-optimization.png"), fullPage: true });

  await page.context().clearCookies();
  await installResident(page, { mapAvailable: false });
  await page.goto("/dashboard");
  await expect(page.locator(".alert-error").filter({ hasText: "Mapbox" })).toBeVisible({ timeout: 8_000 });
  await page.screenshot({ path: path.join(evidenceDir, "06-provider-unavailable.png"), fullPage: true });
});

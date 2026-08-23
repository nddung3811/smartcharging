import { expect } from "@playwright/test";

export const API_BASE = process.env.P036_E2E_API_URL || "http://127.0.0.1:8000";
export const REQUEST_TEXT = "I need 20 kWh before 18:00, CCS2, prefer Station C.";

export async function resetProduct(request) {
  const response = await request.post(`${API_BASE}/api/product/demo/control`, { data: { action: "reset" } });
  expect(response.ok()).toBeTruthy();
  const snapshot = await response.json();
  expect(snapshot.request).toBeNull();
  return snapshot;
}

export async function snapshot(request) {
  const response = await request.get(`${API_BASE}/api/product/snapshot`);
  expect(response.ok()).toBeTruthy();
  return response.json();
}

export async function submitRecommendation(page, text = REQUEST_TEXT) {
  await page.locator("#driver-message").fill(text);
  await page.getByRole("button", { name: "Gửi tới P-036" }).click();
  await expect(page.getByText("Đang đánh giá mạng sạc…")).toBeVisible();
  await expect(page.getByRole("heading", { name: "So sánh phương án hiện hành" })).toBeVisible();
  await expect(page.getByTestId("option-station-b")).toBeVisible();
}

export async function selectStation(page, stationLetter) {
  const stationId = `station-${stationLetter.toLowerCase()}`;
  const stationName = `Trạm ${stationLetter.toUpperCase()}`;
  const option = page.getByTestId(`option-${stationId}`);
  const button = option.getByRole("button", { name: `Chọn ${stationName}` });
  await button.click();
  await expect(page.getByText(new RegExp(`Bạn đã chọn(?: lại)? ${stationName}`))).toBeVisible();
  await expect(button).toBeDisabled();
  await expect(page.getByTestId("action-proposal")).toBeVisible();
  return stationId;
}

export async function triggerFault(page) {
  const controls = page.getByTestId("demo-controls");
  await ensureDemoControlsOpen(controls);
  await controls.getByRole("button", { name: "Kích hoạt lỗi bộ sạc C-02" }).click();
  await expect(page.getByText("Đang kiểm tra phương án thay thế…")).toBeVisible();
  await expect(page.getByTestId("fault-notice")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Phương án thay thế đã xác minh" })).toBeVisible();
}

export async function ensureDemoControlsOpen(controls) {
  if (!(await controls.evaluate((element) => element.open))) {
    await controls.locator("summary").click();
  }
}

export function expectCurrentProposalCoherent(state, stationId) {
  const request = state.request;
  const proposal = request.proposal;
  const offer = state.offers.find((item) => item.station_id === stationId);
  expect(request.accepted_station_id).toBe(stationId);
  expect(proposal).not.toBeNull();
  expect(proposal.request_id).toBe(request.request_id);
  expect(proposal.station_id).toBe(stationId);
  expect(proposal.source_version).toBe(offer.source_version);
  expect(proposal.non_binding).toBe(true);
}

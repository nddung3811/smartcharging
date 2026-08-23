import { expect, test } from "@playwright/test";
import { API_BASE, REQUEST_TEXT, resetProduct, selectStation, triggerFault } from "./driver-helpers.js";

test.beforeEach(async ({ request }) => {
  await resetProduct(request);
});
test("representative Driver fault and Operator mobile workflow", async ({ page, request, browserName }) => {
  const recommendation = await request.post(`${API_BASE}/api/product/driver/chat`, {
    data: { request_id: "RQ-1042", utterance: REQUEST_TEXT },
  });
  expect(recommendation.ok()).toBeTruthy();
  const result = await recommendation.json();
  expect(result.offers?.length, `${browserName} requires a clean verified recommendation`).toBeGreaterThan(0);

  await page.goto("/driver");
  await expect(page.getByRole("heading", { name: "So sánh phương án hiện tại" })).toBeVisible();
  const card = page.getByTestId("option-station-c");
  await card.getByRole("button", { name: "Xem chi tiết" }).click();
  const dialog = card.getByRole("dialog");
  await expect(dialog).toBeVisible();
  const evidence = dialog.locator("details");
  await evidence.locator("summary").click();
  await expect(evidence).toHaveAttribute("open", "");
  await dialog.getByRole("button", { name: /Đóng chi tiết/ }).click();
  await selectStation(page, "C");
  await triggerFault(page);

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/operator");
  await expect(page.getByTestId("attention-charger_fault")).toContainText("RQ-1042");
  await expect(page.getByTestId("station-station-c")).toContainText("FAULTED");
  await page.getByRole("button", { name: "Kiểm tra RQ-1042" }).first().click();
  await expect(page.getByTestId("operator-request-detail")).toBeVisible();
  const dimensions = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }));
  expect(dimensions.scrollWidth).toBe(dimensions.clientWidth);
});

import { expect, test } from "@playwright/test";
import { API_BASE, REQUEST_TEXT, resetProduct } from "./driver-helpers";

test("Operator I — mobile workspace keeps attention, network, detail, timeline and Copilot usable without page overflow", async ({ page, request }) => {
  await resetProduct(request);
  const recommendation = await request.post(`${API_BASE}/api/product/driver/chat`, {
    data: { request_id: "RQ-1042", utterance: REQUEST_TEXT },
  });
  expect(recommendation.ok()).toBeTruthy();
  const fault = await request.post(`${API_BASE}/api/product/demo/control`, { data: { action: "fault" } });
  expect(fault.ok()).toBeTruthy();

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/operator");
  await expect(page.getByTestId("needs-attention")).toBeVisible();
  await expect(page.getByTestId("network-now")).toBeVisible();
  await page.getByRole("button", { name: "Kiểm tra RQ-1042" }).first().click();
  await expect(page.getByTestId("operator-request-detail")).toBeVisible();
  await expect(page.getByTestId("operator-timeline")).toBeVisible();

  const copilot = page.getByTestId("operator-copilot");
  await copilot.locator("#operator-copilot-question").fill("Có phương án thay thế nào đã được xác minh?");
  await copilot.getByRole("button", { name: "Hỏi trợ lý" }).click();
  await expect(copilot.getByText("Trợ lý P-036")).toBeVisible();
  await expect(copilot).toContainText("Kiểm chứng");

  const dimensions = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }));
  expect(dimensions.scrollWidth).toBe(dimensions.clientWidth);
});

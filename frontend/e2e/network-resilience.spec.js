import { expect, test } from "@playwright/test";
import { API_BASE, REQUEST_TEXT, resetProduct } from "./driver-helpers.js";

test.beforeEach(async ({ request }) => {
  await resetProduct(request);
});
test("Operator keeps the last snapshot only with an explicit stale warning and safe GET retry", async ({ page }) => {
  await page.goto("/operator");
  await expect(page.getByTestId("network-now")).toContainText("Đồng hồ mô phỏng: 10:14");

  await page.route("**/api/product/snapshot", (route) => route.abort("failed"));
  await page.getByRole("button", { name: "Làm mới" }).click();
  await expect(page.getByText("Dữ liệu có thể đã cũ vì lần làm mới gần nhất thất bại.")).toBeVisible();
  await expect(page.getByTestId("network-now")).toContainText("Đồng hồ mô phỏng: 10:14");

  await page.unroute("**/api/product/snapshot");
  await page.getByRole("button", { name: "Thử tải lại" }).click();
  await expect(page.getByText("Dữ liệu có thể đã cũ vì lần làm mới gần nhất thất bại.")).toHaveCount(0);
});

test("Comparison transport failure labels retained evidence stale without fabricating rows", async ({ page }) => {
  await page.goto("/operator");
  const comparison = page.getByTestId("policy-comparison");
  await expect(comparison.getByRole("rowheader", { name: /P-036 tối ưu/ })).toBeVisible();

  await page.route("**/api/product/comparison", (route) => route.abort("failed"));
  await page.getByRole("button", { name: "Làm mới" }).click();
  await expect(comparison).toContainText("Không thể tải bảng so sánh chính sách.");
  await expect(comparison).toContainText("Bằng chứng đánh giá bên dưới có thể đã cũ");
  await expect(comparison.getByRole("rowheader", { name: /P-036 tối ưu/ })).toBeVisible();
});

test("Copilot transport failure is separate from business state and exposes no mutation retry", async ({ page, request }) => {
  const recommendation = await request.post(`${API_BASE}/api/product/driver/chat`, {
    data: { request_id: "RQ-1042", utterance: REQUEST_TEXT },
  });
  expect(recommendation.ok()).toBeTruthy();
  const fault = await request.post(`${API_BASE}/api/product/demo/control`, { data: { action: "fault" } });
  expect(fault.ok()).toBeTruthy();

  await page.goto("/operator");
  await page.getByRole("button", { name: "Kiểm tra RQ-1042" }).first().click();
  const copilot = page.getByTestId("operator-copilot");
  await page.route("**/api/product/operator/copilot", (route) => route.abort("failed"));
  await copilot.locator("#operator-copilot-question").fill("Tại sao request này bị gián đoạn?");
  await copilot.getByRole("button", { name: "Hỏi Copilot" }).click();

  await expect(copilot.getByRole("alert")).toContainText("Không thể kết nối tới máy chủ");
  await expect(copilot.getByText("P-036 Copilot")).toHaveCount(0);
  await expect(copilot.getByRole("button", { name: /reserve|commit|move|release|retry/i })).toHaveCount(0);
});

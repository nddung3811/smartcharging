import { expect, test } from "@playwright/test";

import { API_BASE, resetProduct, selectStation } from "./driver-helpers";

test("Driver request survives reload and appears in the Operator queue with the same UUID", async ({ page, request }) => {
  await resetProduct(request);
  const uniqueRequest = `Tôi cần 20 kWh trước 18:00, CCS2. Mã kiểm tra ${Date.now()}.`;

  await page.goto("/driver");
  await page.locator("#driver-message").fill(uniqueRequest);
  await page.getByRole("button", { name: "Gửi tới P-036" }).click();
  await expect(page.getByRole("heading", { name: "So sánh phương án hiện tại" })).toBeVisible();

  const operatorProjection = await request.get(`${API_BASE}/api/product/v2/operator/requests`);
  expect(operatorProjection.ok()).toBeTruthy();
  const requests = (await operatorProjection.json()).requests;
  const persisted = requests.find((item) => item.utterance === uniqueRequest);
  expect(persisted?.request_id).toMatch(/^[0-9a-f-]{36}$/);

  await page.reload();
  await expect(page.getByText(uniqueRequest).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "So sánh phương án hiện tại" })).toBeVisible();
  await selectStation(page, "B");
  const afterSelection = await request.get(`${API_BASE}/api/product/v2/operator/requests/${persisted.request_id}`);
  expect((await afterSelection.json()).status).toBe("SELECTION_SUBMITTED");

  await page.goto("/operator/requests");
  const queueItem = page.getByRole("link", { name: new RegExp(uniqueRequest) });
  await expect(queueItem).toBeVisible();
  await queueItem.click();
  await expect(page.getByRole("heading", { name: persisted.request_id })).toBeVisible();
  await expect(page.getByText(uniqueRequest).first()).toBeVisible();
});

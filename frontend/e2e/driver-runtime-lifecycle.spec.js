import { expect, test } from "@playwright/test";
import {
  API_BASE,
  resetProduct,
  selectStation,
  submitRecommendation,
} from "./driver-helpers";

test("real Product runtime lifecycle retains occupancy through completion and releases it only on departure", async ({ page, request }) => {
  await resetProduct(request);
  await page.goto("/driver");
  await submitRecommendation(page);
  await selectStation(page, "B");

  await page.getByRole("button", { name: "Admit vào Runtime" }).click();
  await expect(page.getByTestId("charging-lifecycle")).toContainText("WAITING");
  let charging = await request.get(`${API_BASE}/api/product/driver/requests/RQ-1042/charging`);
  expect(charging.ok()).toBeTruthy();
  expect((await charging.json()).session.phase).toBe("WAITING");

  await page.getByRole("button", { name: "Kết nối xe" }).click();
  await expect(page.getByTestId("charging-lifecycle")).toContainText("CONNECTED_CHARGING");
  charging = await request.get(`${API_BASE}/api/product/driver/requests/RQ-1042/charging`);
  expect((await charging.json()).session.phase).toBe("CONNECTED_CHARGING");

  await page.getByLabel("Runtime minute").fill("620");
  await page.getByLabel("Năng lượng còn lại (kWh)").fill("0");
  await page.getByRole("button", { name: "Ghi nhận RuntimeObservation" }).click();
  await expect(page.getByTestId("charging-lifecycle")).toContainText("CONNECTED_COMPLETE");
  await expect(page.getByTestId("charging-lifecycle")).toContainText("xe vẫn đang chiếm bộ sạc");
  charging = await request.get(`${API_BASE}/api/product/driver/requests/RQ-1042/charging`);
  let state = await charging.json();
  expect(state.session.phase).toBe("CONNECTED_COMPLETE");
  expect(state.occupancy_retained).toBe(true);

  await page.getByLabel("Runtime minute").fill("621");
  await page.getByRole("button", { name: "Xác nhận xe rời đi" }).click();
  await expect(page.getByTestId("charging-lifecycle")).toContainText("occupancy đã được giải phóng");
  state = await (await request.get(`${API_BASE}/api/product/driver/requests/RQ-1042/charging`)).json();
  expect(state.session).toBeNull();
  expect(state.occupancy_retained).toBe(false);
});

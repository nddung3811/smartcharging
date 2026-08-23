import { expect, test } from "@playwright/test";
import {
  expectCurrentProposalCoherent,
  resetProduct,
  selectStation,
  snapshot,
  submitRecommendation,
} from "./driver-helpers";

test.beforeEach(async ({ page, request }) => {
  await resetProduct(request);
  await page.goto("/driver");
});

test("A — explicit acceptance is separated from revalidation and creates a current non-binding proposal", async ({ page, request }) => {
  await submitRecommendation(page);
  await expect(page.getByTestId("decision-rail")).toHaveAttribute("data-variant", "verified");
  await expect(page.getByTestId("rail-driver-choice")).toHaveAttribute("data-state", "pending");

  await selectStation(page, "B");
  await expect(page.getByTestId("rail-driver-choice")).toHaveAttribute("data-state", "passed");
  await expect(page.getByTestId("rail-latest-state")).toHaveAttribute("data-state", "passed");
  await expect(page.getByTestId("rail-action-proposal")).toHaveAttribute("data-state", "passed");
  await expect(page.getByTestId("action-proposal")).toContainText("Phương án này chưa giữ chỗ");
  await expect(page.getByText("Đặt chỗ thành công")).toHaveCount(0);
  await expect(page.getByText("Đã commit phiên sạc")).toHaveCount(0);

  expectCurrentProposalCoherent(await snapshot(request), "station-b");
});

test("B — Why keeps the current Top-K coherent before acceptance", async ({ page, request }) => {
  await submitRecommendation(page);
  const before = await snapshot(request);
  const beforeIds = before.offers.map((offer) => offer.offer_id);

  const card = page.getByTestId("option-station-c");
  await card.getByRole("button", { name: "Xem chi tiết" }).click();
  const dialog = card.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Tại sao phương án này?" }).click();
  await expect(page.getByText(/Trạm C đã được kiểm tra khả năng phục vụ/).last()).toBeVisible();
  const afterWhy = await snapshot(request);
  expect(afterWhy.offers.map((offer) => offer.offer_id)).toEqual(beforeIds);

  await selectStation(page, "C");
  expectCurrentProposalCoherent(await snapshot(request), "station-c");
});

test("C — location recommendation renders the real map and preserves coordinate directions", async ({ page, context }) => {
  await context.grantPermissions(["geolocation"], { origin: "http://127.0.0.1:3000" });
  await context.setGeolocation({ latitude: 21.0285, longitude: 105.8542 });
  await page.goto("/driver");
  await expect(page.locator("select").first()).not.toHaveValue("");
  const vehicleSetup = page.getByTestId("vehicle-location-setup");
  await vehicleSetup.getByLabel("Pin mục tiêu (%)").fill("25");
  await vehicleSetup.getByLabel("Hạn hoàn tất").fill("23:59");
  await page.getByRole("button", { name: "Tạo yêu cầu sạc" }).click();
  await expect(page.getByTestId("canonical-request")).toBeVisible();
  await page.getByRole("button", { name: "Dùng vị trí trình duyệt" }).click();
  await page.getByRole("button", { name: "Tìm trạm phù hợp" }).click();
  const locationMap = page.getByTestId("location-map");
  await expect(locationMap.locator(".leaflet-container")).toBeVisible({ timeout: 120_000 });
  await expect(locationMap.locator('path[class*="mapStation"]')).toHaveCount(10);

  const firstCard = page.locator('[data-testid^="option-"]').first();
  if (await firstCard.count()) {
    const directions = firstCard.getByRole("link", { name: "Chỉ đường" });
    const href = await directions.getAttribute("href");
    const url = new URL(href);
    expect(url.origin).toBe("https://www.google.com");
    expect(url.searchParams.get("origin")).toBe("21.0285,105.8542");
    expect(url.searchParams.get("destination")).toMatch(/^-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?$/);
    expect(url.searchParams.get("travelmode")).toBe("driving");
    await firstCard.getByRole("button", { name: "Xem chi tiết" }).click();
    await expect(firstCard).toHaveAttribute("data-map-selected", "true");
  }
});

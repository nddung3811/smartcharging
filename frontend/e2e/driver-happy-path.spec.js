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
  await expect(page.getByTestId("action-proposal")).toContainText("Đây là đề xuất không ràng buộc");
  await expect(page.getByText("Đặt chỗ thành công")).toHaveCount(0);
  await expect(page.getByText("Đã commit phiên sạc")).toHaveCount(0);

  expectCurrentProposalCoherent(await snapshot(request), "station-b");
});

test("B — Why keeps the current Top-K coherent before acceptance", async ({ page, request }) => {
  await submitRecommendation(page);
  const before = await snapshot(request);
  const beforeIds = before.offers.map((offer) => offer.offer_id);

  await page.getByTestId("option-station-c").getByRole("button", { name: "Tại sao phương án này?" }).click();
  await expect(page.getByText(/station-c is currently VERIFIED_FEASIBLE/)).toBeVisible();
  const afterWhy = await snapshot(request);
  expect(afterWhy.offers.map((offer) => offer.offer_id)).toEqual(beforeIds);

  await selectStation(page, "C");
  expectCurrentProposalCoherent(await snapshot(request), "station-c");
});

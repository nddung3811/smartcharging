import { expect, test } from "@playwright/test";
import {
  expectCurrentProposalCoherent,
  resetProduct,
  selectStation,
  snapshot,
  submitRecommendation,
  triggerFault,
} from "./driver-helpers";

test("mobile 390px supports the complete acceptance and recovery flow without horizontal overflow", async ({ page, request }) => {
  await resetProduct(request);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/driver");
  await submitRecommendation(page);
  await selectStation(page, "C");
  await triggerFault(page);
  await selectStation(page, "B");
  expectCurrentProposalCoherent(await snapshot(request), "station-b");

  const dimensions = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }));
  expect(dimensions.scrollWidth).toBe(dimensions.clientWidth);
  await expect(page.getByTestId("decision-rail")).toBeVisible();
  await expect(page.getByTestId("action-proposal")).toBeVisible();
});

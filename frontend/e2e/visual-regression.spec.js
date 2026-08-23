import { expect, test } from "@playwright/test";
import {
  API_BASE,
  REQUEST_TEXT,
  ensureDemoControlsOpen,
  resetProduct,
  selectStation,
} from "./driver-helpers.js";

const SNAPSHOT_OPTIONS = {
  animations: "disabled",
  caret: "hide",
  maxDiffPixelRatio: 0.002,
};
const PAGE_SNAPSHOT_OPTIONS = { ...SNAPSHOT_OPTIONS, fullPage: true };

test.beforeEach(async ({ request }) => {
  await resetProduct(request);
});

test("clean Driver and Operator layouts retain their desktop and mobile hierarchy", async ({ page }) => {
  await page.goto("/operator");
  await expect(page.getByTestId("network-now")).toBeVisible();
  await expect(page.getByRole("rowheader", { name: /P-036 Optimized/ })).toBeVisible();
  await expect(page).toHaveScreenshot("operator-clean.png", PAGE_SNAPSHOT_OPTIONS);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page).toHaveScreenshot("operator-clean-mobile.png", PAGE_SNAPSHOT_OPTIONS);

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/driver");
  await expect(page.locator("#driver-message")).toBeVisible();
  await expect(page).toHaveScreenshot("driver-empty.png", PAGE_SNAPSHOT_OPTIONS);
});

test("verified decision and ActionProposal retain their hierarchy", async ({ page, request, browserName }) => {
  const recommendation = await request.post(`${API_BASE}/api/product/driver/chat`, {
    data: { request_id: "RQ-1042", utterance: REQUEST_TEXT },
  });
  expect(recommendation.ok()).toBeTruthy();
  const result = await recommendation.json();
  expect(result.offers?.length, `${browserName} requires a clean verified recommendation`).toBeGreaterThan(0);

  await page.goto("/driver");
  await expect(page.getByRole("heading", { name: "So sánh phương án hiện hành" })).toBeVisible();
  await expect(page).toHaveScreenshot("driver-top-k.png", PAGE_SNAPSHOT_OPTIONS);

  await selectStation(page, "C");
  await expect(page.getByTestId("action-proposal")).toHaveScreenshot("driver-action-proposal.png", SNAPSHOT_OPTIONS);
});

test("fault visual baselines use invariant Runtime artifacts across reroute outcomes", async ({ page, request, browserName }) => {
  const recommendation = await request.post(`${API_BASE}/api/product/driver/chat`, {
    data: { request_id: "RQ-1042", utterance: REQUEST_TEXT },
  });
  expect(recommendation.ok()).toBeTruthy();
  const result = await recommendation.json();
  expect(result.offers?.length, `${browserName} requires a clean verified recommendation`).toBeGreaterThan(0);

  await page.goto("/driver");
  await selectStation(page, "C");
  const controls = page.getByTestId("demo-controls");
  await ensureDemoControlsOpen(controls);
  await controls.getByRole("button", { name: "Kích hoạt lỗi bộ sạc C-02" }).click();
  await expect(page.getByTestId("fault-notice")).toBeVisible();
  await expect(page.getByTestId("affected-session")).toHaveScreenshot("driver-affected-session.png", SNAPSHOT_OPTIONS);

  await page.goto("/operator");
  await expect(page.getByTestId("station-station-c")).toContainText("FAULTED");
  await expect(page.getByTestId("station-station-c")).toHaveScreenshot("operator-fault-station.png", SNAPSHOT_OPTIONS);
  await page.getByRole("button", { name: "Kiểm tra RQ-1042" }).first().click();
  await expect(page.getByTestId("operator-affected-work")).toHaveScreenshot("operator-affected-work.png", SNAPSHOT_OPTIONS);
});

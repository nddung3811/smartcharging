import { expect, test } from "@playwright/test";
import { resetProduct } from "./driver-helpers.js";

const VIEWPORTS = [
  { width: 1440, height: 1000 },
  { width: 1280, height: 800 },
  { width: 1024, height: 768 },
  { width: 768, height: 1024 },
  { width: 430, height: 932 },
  { width: 390, height: 844 },
  { width: 375, height: 812 },
];

async function expectNoPageOverflow(page, label) {
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const dimensions = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }));
  expect(dimensions.scrollWidth, `${label} page-level horizontal overflow`).toBe(dimensions.clientWidth);
}

test.beforeEach(async ({ request }) => {
  await resetProduct(request);
});
test("Driver remains usable without page overflow at the Phase 4 viewport matrix", async ({ page }) => {
  await page.goto("/driver");
  await expect(page.locator("#driver-message")).toBeVisible();
  for (const viewport of VIEWPORTS) {
    await page.setViewportSize(viewport);
    await expectNoPageOverflow(page, `Driver ${viewport.width}x${viewport.height}`);
    const composer = await page.locator("#driver-message").boundingBox();
    expect(composer?.height).toBeGreaterThanOrEqual(44);
  }
});

test("Operator remains usable without page overflow at the Phase 4 viewport matrix", async ({ page }) => {
  await page.goto("/operator");
  await expect(page.getByTestId("network-now")).toBeVisible();
  for (const viewport of VIEWPORTS) {
    await page.setViewportSize(viewport);
    await expectNoPageOverflow(page, `Operator ${viewport.width}x${viewport.height}`);
    await expect(page.getByTestId("needs-attention")).toBeVisible();
    await expect(page.getByTestId("operator-copilot")).toBeVisible();
  }
});

test("Operator detail routes contain their own long/table content at tablet and mobile sizes", async ({ page }) => {
  const routes = [
    "/operator/requests/RQ-1042",
    "/operator/stations/station-c",
    "/operator/events",
  ];
  for (const route of routes) {
    await page.goto(route);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    for (const viewport of [{ width: 1024, height: 768 }, { width: 390, height: 844 }]) {
      await page.setViewportSize(viewport);
      await expectNoPageOverflow(page, `${route} ${viewport.width}x${viewport.height}`);
    }
  }
});

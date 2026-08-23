import { expect, test } from "@playwright/test";
import { resetProduct, submitRecommendation } from "./driver-helpers.js";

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

test("Driver decision cards remain in document flow while scrolling on desktop", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 800 });
  await page.goto("/driver");
  await submitRecommendation(page);

  const decision = page.locator("aside:has(#current-decision-title)");
  const rail = page.getByTestId("decision-rail");
  await expect(rail).toBeVisible();
  const optionHeights = await page.locator('[data-testid^="option-"]').evaluateAll((cards) => cards.map((card) => card.getBoundingClientRect().height));
  expect(Math.max(...optionHeights)).toBeLessThan(220);
  const before = await page.evaluate(() => {
    const decisionRect = document.querySelector("aside:has(#current-decision-title)").getBoundingClientRect();
    const railRect = document.querySelector('[data-testid="decision-rail"]').getBoundingClientRect();
    return {
      decisionTop: decisionRect.top,
      decisionBottom: decisionRect.bottom,
      railTop: railRect.top,
    };
  });

  expect(before.decisionBottom).toBeLessThanOrEqual(before.railTop);
  await page.evaluate(() => window.scrollBy(0, 600));
  await expect(decision).not.toBeInViewport();
  const after = await page.evaluate(() => {
    const decisionRect = document.querySelector("aside:has(#current-decision-title)").getBoundingClientRect();
    const railRect = document.querySelector('[data-testid="decision-rail"]').getBoundingClientRect();
    return {
      decisionTop: decisionRect.top,
      decisionBottom: decisionRect.bottom,
      railTop: railRect.top,
    };
  });

  expect(after.decisionTop).toBeLessThan(before.decisionTop - 500);
  expect(after.decisionBottom).toBeLessThanOrEqual(after.railTop);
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

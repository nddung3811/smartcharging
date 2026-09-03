import { expect, test } from "@playwright/test";

for (const width of [320, 360, 375, 390, 430]) {
  test(`Landing is compact and fits ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/");

    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("link", { name: /Đăng nhập/ })).toHaveAttribute("href", "/login");
    await expect(page.getByRole("link", { name: /Bắt đầu sử dụng/ })).toHaveAttribute("href", "/register");
    await expect(page.locator('a[href="#capabilities"]')).toBeHidden();
    await expect(page.locator("#capabilities")).toBeVisible();
    await expect(page.locator(".trust-row > span")).toHaveCount(3);
    const benefitDescriptions = page.locator(".benefit-description");
    await expect(benefitDescriptions).toHaveCount(3);
    expect(await benefitDescriptions.evaluateAll((items) => items.every((item) => item.getClientRects().length > 0))).toBe(true);

    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    expect(overflow).toBe(false);
    const wrappedBenefits = await page.locator(".benefit-mobile-label").evaluateAll((labels) =>
      labels.filter((label) => label.getClientRects().length !== 1).length,
    );
    expect(wrappedBenefits).toBe(0);
    const benefitLayout = await page.locator(".trust-row").evaluate((card) => ({
      columns: getComputedStyle(card).gridTemplateColumns.split(" ").length,
      overflowX: getComputedStyle(card).overflowX,
      fits: card.scrollWidth <= card.clientWidth,
      flow: getComputedStyle(card).gridAutoFlow,
    }));
    expect(benefitLayout).toEqual({ columns: 1, overflowX: "hidden", fits: true, flow: "row" });

    const unloadedAssets = await page.locator(".landing img").evaluateAll((images) =>
      images.filter((image) => !image.complete || image.naturalWidth === 0).length,
    );
    expect(unloadedAssets).toBe(0);

    for (const button of await page.locator(".landing-nav .button, .hero-actions .button").all()) {
      const box = await button.boundingBox();
      if (!box) continue;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(width + 1);
      expect(box.height).toBeGreaterThanOrEqual(44);
    }

    if (process.env.LANDING_CAPTURE_WIDTH === String(width) && process.env.LANDING_CAPTURE_PATH) {
      await page.screenshot({ path: process.env.LANDING_CAPTURE_PATH, fullPage: true });
    }
  });
}

test("Landing keeps the desktop composition", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/");

  await expect(page.locator('a[href="#capabilities"]')).toBeVisible();
  await expect(page.locator(".energy-orbit")).toBeVisible();
  await expect(page.locator(".capabilities article")).toHaveCount(3);
  expect(await page.locator(".benefit-description").evaluateAll((items) => items.every((item) => getComputedStyle(item).display === "none"))).toBe(true);
  expect(await page.locator(".benefit-desktop-label").evaluateAll((items) => items.every((item) => item.getClientRects().length > 0))).toBe(true);
  await expect(page.getByRole("link", { name: /Đăng nhập/ })).toHaveAttribute("href", "/login");
  await expect(page.getByRole("link", { name: /Bắt đầu sử dụng/ })).toHaveAttribute("href", "/register");

  const heroColumns = await page.locator(".hero").evaluate((hero) =>
    getComputedStyle(hero).gridTemplateColumns.split(" ").length,
  );
  expect(heroColumns).toBe(2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
});

test("Landing separates returning and new resident navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");

  await page.getByRole("link", { name: /Đăng nhập/ }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goBack();
  await expect(page).toHaveURL(/\/$/);

  await page.getByRole("link", { name: /Bắt đầu sử dụng/ }).click();
  await expect(page).toHaveURL(/\/register$/);
  await expect(page.getByRole("heading", { name: "Tạo tài khoản" })).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(/\/$/);
});

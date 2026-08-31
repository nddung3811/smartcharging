import { expect, test } from "@playwright/test";

for (const width of [320, 360, 375, 390, 430]) {
  test(`Login shares Landing branding at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/");

    const landingLogo = page.locator(".landing-brand-logo");
    await expect(landingLogo).toBeVisible();
    const landingAsset = await landingLogo.evaluate((image) => image.currentSrc);
    const landingBox = await landingLogo.boundingBox();

    await page.goto("/login");
    const loginBrand = page.locator(".login-mobile-brand");
    const loginLogo = loginBrand.locator(".auth-brand-logo");
    await expect(loginBrand).toBeVisible();
    await expect(loginBrand).toContainText("SmartCharging");
    await expect(loginLogo).toBeVisible();
    await expect(page.getByRole("button", { name: "Đăng nhập" })).toBeVisible();

    const loginAsset = await loginLogo.evaluate((image) => image.currentSrc);
    const loginBox = await loginLogo.boundingBox();
    expect(loginAsset).toBe(landingAsset);
    expect(loginBox.width).toBe(landingBox.width);
    expect(loginBox.height).toBe(landingBox.height);
    expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
  });
}

test("Login desktop keeps its two-column layout", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/login");

  await expect(page.locator(".login-desktop-brand .auth-brand-logo")).toBeVisible();
  await expect(page.locator(".auth-copy")).toBeVisible();
  const columns = await page.locator(".auth-panel").evaluate((panel) =>
    getComputedStyle(panel).gridTemplateColumns.split(" ").length,
  );
  expect(columns).toBe(2);
});

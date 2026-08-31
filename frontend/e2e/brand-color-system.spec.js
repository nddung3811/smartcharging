import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 } });

test("public screens share semantic brand and action colors", async ({ page }) => {
  await page.goto("/");

  const tokens = await page.evaluate(() => {
    const styles = getComputedStyle(document.documentElement);
    return {
      brand: styles.getPropertyValue("--brand-green").trim(),
      action: styles.getPropertyValue("--action-green").trim(),
      actionDark: styles.getPropertyValue("--action-green-dark").trim(),
    };
  });
  expect(tokens).toEqual({ brand: "#0aa368", action: "#1f7a4d", actionDark: "#17623d" });

  const landingLogo = await page.locator(".landing-brand-logo").evaluate((image) => image.currentSrc);
  const landingCtaBackground = await page.locator(".hero-actions .button-primary").evaluate(
    (button) => getComputedStyle(button).backgroundImage,
  );
  expect(landingCtaBackground).toContain("rgb(31, 122, 77)");
  expect(landingCtaBackground).toContain("rgb(23, 98, 61)");

  await page.goto("/login");
  expect(await page.locator(".login-mobile-brand .auth-brand-logo").evaluate((image) => image.currentSrc)).toBe(landingLogo);
  const loginCta = page.getByRole("button", { name: "Đăng nhập" });
  await expect(loginCta).toHaveCSS("background-color", "rgb(31, 122, 77)");
  const loginCtaBackground = await loginCta.evaluate((button) => getComputedStyle(button).backgroundImage);
  expect(loginCtaBackground).toContain("rgb(31, 122, 77)");
  expect(loginCtaBackground).toContain("rgb(23, 98, 61)");

  await page.goto("/register");
  expect(await page.locator(".auth-brand-logo").evaluate((image) => image.currentSrc)).toBe(landingLogo);
});

test("authenticated mobile shell uses the shared lightning logo", async ({ page }) => {
  await page.addInitScript(() => {
    sessionStorage.setItem("smart_city_ev_access_token", "brand-system-token");
  });
  await page.route("**/api/v1/**", (route) => {
    const endpoint = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") {
      return route.fulfill({
        json: {
          id: "resident-brand",
          email: "resident@example.com",
          full_name: "Cư dân",
          role: "resident",
          max_search_radius_km: 10,
        },
      });
    }
    return route.fulfill({ json: [] });
  });

  await page.goto("/profile");
  const shellLogo = page.locator(".mobile-header .app-brand-logo");
  await expect(shellLogo).toBeVisible();
  expect(await shellLogo.evaluate((image) => image.currentSrc)).toContain("logo-mark.svg");
  await expect(page.locator(".mobile-header .brand")).toContainText("SmartCharging");
});

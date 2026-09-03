import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 } });

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    sessionStorage.setItem("smart_city_ev_access_token", "mobile-account-token");
  });
  await page.route("**/api/v1/**", (route) => {
    const endpoint = new URL(route.request().url()).pathname.replace(/^\/api\/v1/, "");
    if (endpoint === "/auth/me") {
      return route.fulfill({
        json: {
          id: "admin-mobile",
          email: "admin@example.com",
          full_name: "Quản trị viên",
          role: "admin",
          max_search_radius_km: 10,
        },
      });
    }
    return route.fulfill({ json: [] });
  });
});

test("mobile account menu exposes profile, role switch, and sign out", async ({ page }) => {
  await page.goto("/profile");

  const trigger = page.getByRole("button", { name: "Mở menu tài khoản" });
  await expect(trigger).toBeVisible();
  expect((await trigger.boundingBox()).height).toBeGreaterThanOrEqual(44);

  await trigger.click();
  const menu = page.getByLabel("Tài khoản", { exact: true });
  await expect(menu).toBeVisible();
  await expect(menu.getByRole("link", { name: "Hồ sơ", exact: true })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Mở trung tâm điều hành" })).toBeVisible();
  const signOut = menu.getByRole("button", { name: "Đăng xuất" });
  await expect(signOut).toBeVisible();
  expect((await signOut.boundingBox()).height).toBeGreaterThanOrEqual(44);

  await page.keyboard.press("Escape");
  await expect(page.getByLabel("Tài khoản", { exact: true })).toBeHidden();
  await expect(trigger).toBeFocused();

  await trigger.click();
  await page.getByLabel("Tài khoản", { exact: true }).getByRole("button", { name: "Đăng xuất" }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect(await page.evaluate(() => sessionStorage.getItem("smart_city_ev_access_token"))).toBeNull();
});

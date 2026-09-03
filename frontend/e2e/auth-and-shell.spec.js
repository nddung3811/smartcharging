import { expect, test } from "@playwright/test";

test("login surfaces a backend error without leaving the page", async ({ page }) => {
  await page.route("**/api/v1/auth/login", (route) =>
    route.fulfill({
      status: 401,
      contentType: "application/json",
      body: JSON.stringify({ detail: "Email hoặc mật khẩu không đúng" }),
    }),
  );
  await page.goto("/login");
  await page.getByLabel("Email").fill("resident@example.com");
  const password = page.getByLabel("Mật khẩu", { exact: true });
  await expect(password).toHaveCount(1);
  await password.fill("wrong-password");
  await page.getByRole("button", { name: /Đăng nhập/ }).click();
  await expect(page.locator(".alert-error[role='alert']")).toContainText(
    "Email hoặc mật khẩu không đúng",
  );
  await expect(page).toHaveURL(/\/login$/);
});

test("public shell links login and resident registration", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: /Kết nối tài khoản/ })).toBeVisible();
  await page.getByRole("link", { name: "Đăng ký cư dân" }).click();
  await expect(page).toHaveURL(/\/register$/);
  await expect(page.getByRole("heading").first()).toBeVisible();
});

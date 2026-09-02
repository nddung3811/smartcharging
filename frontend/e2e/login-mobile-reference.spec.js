import { expect, test } from "@playwright/test";

const mobileWidths = [320, 360, 375, 390, 430];

for (const width of mobileWidths) {
  test(`Login reference layout is usable at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/login");

    const backButton = page.getByRole("link", { name: "Quay lại trang chủ" });
    const email = page.getByLabel("Email");
    const password = page.getByLabel("Mật khẩu", { exact: true });
    const submit = page.getByRole("button", { name: /^Đăng nhập/ });
    const panel = page.locator(".login-panel");

    await expect(backButton).toBeVisible();
    await expect(page.locator(".login-mobile-brand")).toContainText("SmartCharging");
    await expect(page.getByText("CHÀO MỪNG TRỞ LẠI", { exact: true })).toBeVisible();
    await expect(page.locator(".login-welcome")).toHaveClass(/register-kicker/);
    await expect(page.locator(".login-welcome img")).toHaveAttribute("src", /mobile-register.*icon-user\.svg/);
    await expect(page.getByRole("heading", { name: "Đăng nhập" })).toBeVisible();
    await expect(page.getByText("Tiếp tục hành trình sạc thông minh của bạn.", { exact: true })).toBeVisible();
    await expect(page.getByText("Sử dụng tài khoản Smart City EV của bạn.", { exact: true })).toBeHidden();
    await expect(email).toBeVisible();
    await expect(password).toBeVisible();
    await expect(submit).toBeVisible();
    await expect(page.locator(".login-security-note")).toBeVisible();
    await expect(page.locator(".password-visibility .login-visibility-icon")).toBeVisible();
    await expect(page.locator(".login-mobile-only")).toHaveCount(0);

    const [backBox, emailBox, passwordBox, submitBox, panelBox] = await Promise.all([
      backButton.boundingBox(),
      email.boundingBox(),
      password.boundingBox(),
      submit.boundingBox(),
      panel.boundingBox(),
    ]);

    expect(backBox.width).toBeGreaterThanOrEqual(44);
    expect(backBox.height).toBeGreaterThanOrEqual(44);
    expect(emailBox.height).toBeGreaterThanOrEqual(52);
    expect(passwordBox.height).toBeGreaterThanOrEqual(52);
    expect(submitBox.height).toBeGreaterThanOrEqual(52);
    expect(panelBox.x).toBeGreaterThanOrEqual(0);
    expect(panelBox.x + panelBox.width).toBeLessThanOrEqual(width);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);

    await password.fill("secret-value");
    await page.getByRole("button", { name: "Hiện ký tự đã nhập" }).click();
    await expect(password).toHaveAttribute("type", "text");
    await expect(page.getByRole("button", { name: "Ẩn ký tự đã nhập" })).toBeVisible();

    const failedImages = await page.locator(".login-page img").evaluateAll((images) =>
      images.filter((image) => !image.complete || image.naturalWidth === 0).map((image) => image.currentSrc),
    );
    expect(failedImages).toEqual([]);

    if (process.env.CAPTURE_LOGIN_REFERENCE && width === 390) {
      await page.screenshot({ path: "test-results/login-mobile-390.png", fullPage: true });
    }
  });
}

test("Login desktop presentation remains two-column", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/login");

  await expect(page.locator(".login-desktop-brand")).toBeVisible();
  await expect(page.locator(".login-mobile-header")).toBeHidden();
  await expect(page.locator(".auth-copy")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Kết nối tài khoản" })).toBeVisible();
  await expect(page.getByText("Sử dụng tài khoản Smart City EV của bạn.", { exact: true })).toBeVisible();
  await expect(page.getByText("Tiếp tục hành trình sạc thông minh của bạn.", { exact: true })).toBeHidden();
  await expect(page.getByLabel("Email")).toHaveAttribute("placeholder", "resident@example.com");
  await expect(page.getByLabel("Mật khẩu", { exact: true })).toHaveAttribute("placeholder", "••••••••");
  await expect(page.locator(".login-welcome")).toBeHidden();
  await expect(page.locator(".login-divider")).toBeHidden();
  const desktopFieldIcons = page.locator(".login-field-icon");
  await expect(desktopFieldIcons).toHaveCount(2);
  expect(await desktopFieldIcons.evaluateAll((icons) =>
    icons.every((icon) => getComputedStyle(icon).display === "none"),
  )).toBe(true);
  await expect(page.locator(".login-visibility-icon")).toBeHidden();
  await expect(page.locator(".password-visibility .nav-svg")).toBeVisible();
  await expect(page.locator(".login-mobile-only")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Đăng nhập" })).toHaveCSS("background-image", "none");
  const columns = await page.locator(".login-panel").evaluate((panel) =>
    getComputedStyle(panel).gridTemplateColumns.split(" ").length,
  );
  expect(columns).toBe(2);
});

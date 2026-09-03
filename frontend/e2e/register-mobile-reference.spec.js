import { expect, test } from "@playwright/test";

for (const width of [320, 360, 375, 390, 430]) {
  test(`Register reference layout is usable at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/register");

    const backButton = page.getByRole("link", { name: "Quay lại trang chủ" });
    const submit = page.getByRole("button", { name: "Đăng ký →" });
    const panel = page.locator(".register-panel");
    const fields = [
      page.getByLabel("Họ tên"),
      page.getByLabel("Email"),
      page.getByLabel("Mật khẩu", { exact: true }),
      page.getByLabel("Nhập lại mật khẩu", { exact: true }),
    ];

    await expect(backButton).toBeVisible();
    await expect(page.locator(".register-mobile-header")).toContainText("SmartCharging");
    await expect(page.getByText("ĐĂNG KÝ", { exact: true }).first()).toBeVisible();
    await expect(page.getByRole("heading", { name: "Tạo tài khoản" })).toBeVisible();
    await expect(page.locator(".register-security-note")).toBeVisible();
    await expect(submit).toBeVisible();

    for (const field of fields) {
      await expect(field).toBeVisible();
      expect((await field.boundingBox()).height).toBeGreaterThanOrEqual(52);
    }

    const [backBox, submitBox, panelBox] = await Promise.all([
      backButton.boundingBox(),
      submit.boundingBox(),
      panel.boundingBox(),
    ]);
    expect(backBox.width).toBeGreaterThanOrEqual(44);
    expect(backBox.height).toBeGreaterThanOrEqual(44);
    expect(submitBox.height).toBeGreaterThanOrEqual(52);
    expect(panelBox.x).toBeGreaterThanOrEqual(0);
    expect(panelBox.x + panelBox.width).toBeLessThanOrEqual(width);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);

    const failedImages = await page.locator(".register-page img").evaluateAll((images) =>
      images.filter((image) => !image.complete || image.naturalWidth === 0).map((image) => image.currentSrc),
    );
    expect(failedImages).toEqual([]);

    if (process.env.CAPTURE_REGISTER_REFERENCE && width === 390) {
      await page.screenshot({ path: "test-results/register-mobile-390.png", fullPage: true });
    }
  });
}

test("Register keeps its desktop presentation", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/register");

  await expect(page.locator(".login-desktop-brand")).toBeVisible();
  await expect(page.locator(".register-mobile-header")).toBeHidden();
  await expect(page.locator(".auth-copy")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tạo tài khoản cư dân" })).toBeVisible();
  await expect(page.locator(".register-kicker")).toBeHidden();
  await expect(page.locator(".register-mobile-copy")).toBeHidden();
  await expect(page.locator(".register-security-note")).toBeHidden();
  await expect(page.locator(".login-divider")).toBeHidden();
  await expect(page.locator(".password-visibility .nav-svg").first()).toBeVisible();
  expect(await page.getByLabel("Họ tên").evaluate((input) => getComputedStyle(input, "::placeholder").color)).toBe("rgba(0, 0, 0, 0)");
  expect(await page.locator(".register-panel").evaluate((panel) =>
    getComputedStyle(panel).gridTemplateColumns.split(" ").length,
  )).toBe(2);
});

test("Register preserves password validation and request contract", async ({ page }) => {
  let requestBody = null;
  await page.route("**/api/v1/auth/register", async (route) => {
    requestBody = route.request().postDataJSON();
    await route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: "Email đã tồn tại" }) });
  });
  await page.goto("/register");

  await page.getByLabel("Họ tên").fill("Nguyễn An");
  await page.getByLabel("Email").fill("an@example.com");
  await page.getByLabel("Mật khẩu", { exact: true }).fill("password-1");
  await page.getByLabel("Nhập lại mật khẩu", { exact: true }).fill("password-2");
  await page.getByRole("button", { name: "Đăng ký →" }).click();
  await expect(page.locator(".alert-error[role='alert']")).toContainText("Mật khẩu nhập lại chưa khớp.");
  expect(requestBody).toBeNull();

  await page.getByLabel("Nhập lại mật khẩu", { exact: true }).fill("password-1");
  await page.getByRole("button", { name: "Đăng ký →" }).click();
  await expect(page.locator(".alert-error[role='alert']")).toContainText("Email đã tồn tại");
  expect(requestBody).toEqual({ full_name: "Nguyễn An", email: "an@example.com", password: "password-1" });
  await expect(page).toHaveURL(/\/register$/);
});

test("Register input icons share the default secondary color", async ({ page }) => {
  await page.goto("/register");
  const userIconSource = await page.evaluate(() =>
    fetch("/mobile-register/icon-user.svg").then((response) => response.text()),
  );
  expect(userIconSource).toContain("#667085");
  expect(userIconSource).not.toContain("#0AA368");
});

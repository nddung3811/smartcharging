import path from "node:path";

import { expect, test } from "@playwright/test";

const enabled = process.env.M15_CROSS_ROLE_LIVE === "1";
const operatorEmail = process.env.M15_OPERATOR_EMAIL;
const operatorPassword = process.env.M15_OPERATOR_PASSWORD;
const evidenceDir = path.resolve(process.cwd(), "../docs/benchmarks/m15-live-screenshots");

function randomAccount(prefix) {
  return {
    fullName: "Cư dân M15 live",
    email: `${prefix}.${Date.now()}@example.com`,
    password: `M15-${crypto.randomUUID()}-aA!`,
  };
}

async function isolateBrowserMapProvider(page) {
  await page.route("https://api.mapbox.com/**", (route) => {
    if (route.request().url().includes("/styles/v1/")) {
      return route.fulfill({ json: { version: 8, name: "M15 live UI style", sources: {}, layers: [] } });
    }
    return route.fulfill({ status: 204, body: "" });
  });
}

async function login(page, email, password) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(password);
  await page.getByRole("button", { name: /Đăng nhập/ }).click();
  await expect(page).toHaveURL(/\/(dashboard|operator)$/, { timeout: 30_000 });
}

test.describe("M15 one-shot AWS cross-role flow", () => {
  test.skip(!enabled, "Set M15_CROSS_ROLE_LIVE=1 for the explicitly approved live flow.");
  test.skip(!operatorEmail || !operatorPassword, "Ephemeral staging Operator credential is required.");
  test.setTimeout(240_000);

  test("Driver form to Operator schedule and physical check-in", async ({ browser }) => {
    const driver = randomAccount("m15.driver");
    const driverContext = await browser.newContext({
      baseURL: "http://127.0.0.1:3100",
      geolocation: { latitude: 20.985, longitude: 105.85 },
      permissions: ["geolocation"],
      viewport: { width: 1440, height: 900 },
    });
    const driverPage = await driverContext.newPage();
    await isolateBrowserMapProvider(driverPage);
    let requestRecord = null;
    let recommendation = null;
    driverPage.on("response", async (response) => {
      const url = new URL(response.url());
      if (response.status() >= 300) return;
      if (url.pathname.endsWith("/charging-requests") && response.request().method() === "POST") {
        requestRecord = await response.json();
      }
      if (url.pathname.includes("/verified-decisions/requests/") && url.pathname.endsWith("/recommend")) {
        recommendation = await response.json();
      }
    });

    await driverPage.goto("/register");
    await driverPage.getByLabel("Họ tên").fill(driver.fullName);
    await driverPage.getByLabel("Email").fill(driver.email);
    await driverPage.getByLabel("Mật khẩu", { exact: true }).fill(driver.password);
    await driverPage.getByLabel("Nhập lại mật khẩu", { exact: true }).fill(driver.password);
    await driverPage.getByRole("button", { name: /Đăng ký/ }).click();
    await expect(driverPage).toHaveURL(/\/dashboard$/);

    await driverPage.getByRole("link", { name: "Xe", exact: true }).click();
    await driverPage.getByRole("button", { name: "+ Thêm xe" }).click();
    await driverPage.getByRole("button", { name: "Lưu xe" }).click();
    await driverPage.getByRole("link", { name: "Bản đồ", exact: true }).click();
    await driverPage.getByRole("button", { name: "Sử dụng xe này" }).click();
    await driverPage.getByRole("button", { name: /Lập kế hoạch sạc/ }).click();
    await expect(driverPage.getByLabel("Xe").locator("option")).toHaveCount(1);
    const deadline = new Date(Date.now() + 6 * 60 * 60 * 1000);
    const localDeadline = new Date(deadline.getTime() - deadline.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
    await driverPage.getByLabel("Pin hiện tại (%)").fill("18");
    await driverPage.getByLabel("Pin mục tiêu (%)").fill("35");
    await driverPage.getByLabel("Hoàn tất trước").fill(localDeadline);
    await driverPage.getByRole("button", { name: "Dùng vị trí hiện tại" }).click();
    await expect(driverPage.getByText("✓ Vị trí hiện tại")).toBeVisible();
    await driverPage.screenshot({ path: path.join(evidenceDir, "01-live-driver-form-desktop.png"), fullPage: true });
    await driverPage.getByRole("button", { name: "Tìm phương án" }).click();
    await expect(driverPage.getByRole("heading", { name: "Trạm trợ lý đề xuất" })).toBeVisible({ timeout: 90_000 });
    expect(requestRecord?.source).toBe("form");
    expect(recommendation?.offers?.length).toBeGreaterThan(0);
    await driverPage.screenshot({ path: path.join(evidenceDir, "02-live-recommendation-desktop.png"), fullPage: true });

    await expect(driverPage.getByRole("button", { name: "Chọn phương án này" })).toBeEnabled();
    await driverPage.getByRole("button", { name: "Chọn phương án này" }).click();
    await expect(driverPage).toHaveURL(/\/dashboard\/charging$/, { timeout: 90_000 });
    await expect(driverPage.getByText("Đã xác nhận · chưa cắm sạc")).toBeVisible();
    await driverPage.screenshot({ path: path.join(evidenceDir, "03-live-reservation-desktop.png"), fullPage: true });

    await driverPage.getByRole("button", { name: "Đăng xuất" }).click();
    await login(driverPage, driver.email, driver.password);
    await driverPage.goto("/dashboard");
    await driverPage.getByRole("button", { name: /Lập kế hoạch sạc/ }).click();
    await expect(driverPage.getByText(/Yêu cầu gần nhất:/)).not.toContainText("pending");
    await driverPage.getByRole("button", { name: "Đóng biểu mẫu" }).click();

    const operatorContext = await browser.newContext({ baseURL: "http://127.0.0.1:3100", viewport: { width: 1440, height: 900 } });
    const operatorPage = await operatorContext.newPage();
    await login(operatorPage, operatorEmail, operatorPassword);
    await expect(operatorPage).toHaveURL(/\/operator$/);
    await expect(operatorPage.getByText(`Yêu cầu ${requestRecord.id.slice(0, 8)}`)).toBeVisible({ timeout: 30_000 });
    await expect(operatorPage.getByText("Lịch đã được kiểm tra và xác nhận")).toBeVisible();
    await operatorPage.screenshot({ path: path.join(evidenceDir, "04-live-operator-desktop.png"), fullPage: true });

    await driverPage.goto("/dashboard/charging");
    await driverPage.getByRole("button", { name: "Cắm sạc" }).click();
    await expect(driverPage.getByText(/Đã cắm/)).toBeVisible({ timeout: 30_000 });
    await operatorPage.getByRole("button", { name: "Làm mới" }).click();
    await expect(operatorPage.getByText("Không có phiên sạc hoạt động.")).toHaveCount(0);
    await operatorPage.screenshot({ path: path.join(evidenceDir, "05-live-check-in-operator.png"), fullPage: true });

    const mobileContext = await browser.newContext({
      baseURL: "http://127.0.0.1:3100",
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
    });
    const mobilePage = await mobileContext.newPage();
    await isolateBrowserMapProvider(mobilePage);
    await login(mobilePage, driver.email, driver.password);
    await mobilePage.goto("/dashboard/charging");
    await expect(mobilePage.getByText(/Đã cắm/)).toBeVisible();
    await mobilePage.screenshot({ path: path.join(evidenceDir, "06-live-driver-mobile.png"), fullPage: true });

    await mobileContext.close();
    await operatorContext.close();
    await driverContext.close();
  });
});

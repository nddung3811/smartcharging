import path from "node:path";

import { expect, test } from "@playwright/test";

const enabled = process.env.M15_CROSS_ROLE_RESUME === "1";
const driverEmail = process.env.M15_DRIVER_EMAIL;
const driverPassword = process.env.M15_DRIVER_PASSWORD;
const operatorEmail = process.env.M15_OPERATOR_EMAIL;
const operatorPassword = process.env.M15_OPERATOR_PASSWORD;
const evidenceDir = path.resolve(process.cwd(), "../docs/benchmarks/m15-live-screenshots");

async function login(page, email, password, destination) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(password);
  await page.getByRole("button", { name: /Đăng nhập/ }).click();
  await expect(page).toHaveURL(destination, { timeout: 30_000 });
}

async function isolateBrowserMapProvider(page) {
  await page.route("https://api.mapbox.com/**", (route) => {
    if (route.request().url().includes("/styles/v1/")) {
      return route.fulfill({ json: { version: 8, name: "M15 live UI style", sources: {}, layers: [] } });
    }
    return route.fulfill({ status: 204, body: "" });
  });
}

async function acceptVehiclePickerIfShown(page) {
  const button = page.getByRole("button", { name: "Sử dụng xe này" });
  try {
    await button.click({ timeout: 5_000 });
  } catch {
    if (await page.getByRole("dialog", { name: "Chọn xe đang sử dụng" }).isVisible()) throw new Error("Vehicle picker could not be accepted");
  }
}

test.describe("M15 downstream continuation without another recommendation", () => {
  test.skip(!enabled, "Set M15_CROSS_ROLE_RESUME=1 only to continue an existing live reservation.");
  test.skip(
    !driverEmail || !driverPassword || !operatorEmail || !operatorPassword,
    "Ephemeral staging credentials are required.",
  );
  test.setTimeout(180_000);

  test("durable Driver request, Operator evidence, and physical check-in", async ({ browser }) => {
    const driverContext = await browser.newContext({
      baseURL: "http://127.0.0.1:3100",
      viewport: { width: 1440, height: 900 },
    });
    const driverPage = await driverContext.newPage();
    await isolateBrowserMapProvider(driverPage);
    await login(driverPage, driverEmail, driverPassword, /\/dashboard$/);
    await acceptVehiclePickerIfShown(driverPage);

    await driverPage.getByRole("button", { name: /Lập kế hoạch sạc/ }).click();
    const latestRequest = driverPage.getByText(/Yêu cầu gần nhất:/);
    await expect(latestRequest).toBeVisible();
    await expect(latestRequest).not.toContainText("pending");
    await acceptVehiclePickerIfShown(driverPage);
    await driverPage.getByRole("button", { name: "Đóng biểu mẫu" }).click();
    await driverPage.goto("/dashboard/charging");
    await expect(driverPage.getByText(/Đã xác nhận · chưa cắm sạc|Đang sạc tự động|Đã đạt mức yêu cầu/)).toBeVisible();

    const requestId = await driverPage.evaluate(async () => {
      const token = window.sessionStorage.getItem("smart_city_ev_access_token");
      const response = await fetch("/api/v1/charging-requests?limit=1", {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error(`Charging request lookup failed: ${response.status}`);
      const requests = await response.json();
      if (!requests[0]?.id) throw new Error("No durable charging request found");
      return requests[0].id;
    });

    const operatorContext = await browser.newContext({
      baseURL: "http://127.0.0.1:3100",
      viewport: { width: 1440, height: 900 },
    });
    const operatorPage = await operatorContext.newPage();
    await login(operatorPage, operatorEmail, operatorPassword, /\/operator$/);
    await expect(
      operatorPage.locator(".data-row small", { hasText: `Yêu cầu ${requestId.slice(0, 8)}` }).first(),
    ).toBeVisible({ timeout: 30_000 });
    await expect(operatorPage.getByText("Lịch đã được kiểm tra và xác nhận")).toBeVisible();
    await operatorPage.screenshot({ path: path.join(evidenceDir, "04-live-operator-desktop.png"), fullPage: true });

    const plugButton = driverPage.getByRole("button", { name: "Cắm sạc" });
    if (await plugButton.isVisible()) await plugButton.click();
    await expect(driverPage.getByText(/Đã cắm|Đang sạc tự động|Đã đạt mức yêu cầu/)).toBeVisible({ timeout: 30_000 });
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
    await login(mobilePage, driverEmail, driverPassword, /\/dashboard$/);
    await mobilePage.goto("/dashboard/charging");
    await acceptVehiclePickerIfShown(mobilePage);
    await expect(mobilePage.getByText(/Đã cắm|Đang sạc tự động|Đã đạt mức yêu cầu/)).toBeVisible();
    await mobilePage.screenshot({ path: path.join(evidenceDir, "06-live-driver-mobile.png"), fullPage: true });

    await mobileContext.close();
    await operatorContext.close();
    await driverContext.close();
  });
});

import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const API_BASE = process.env.P036_E2E_API_URL || `http://127.0.0.1:${process.env.P036_E2E_API_PORT || 8100}`;
const PRIMARY_ROUTES = ["/driver", "/operator/requests", "/operator/stations"];
const VIEWPORTS = [
  { width: 1440, height: 1000 },
  { width: 768, height: 1024 },
  { width: 390, height: 844 },
];
let operatorToken = "";

test.beforeEach(async ({ page, request }) => {
  const identity = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  const driver = await request.post(`${API_BASE}/api/product/v2/driver/accounts`, {
    data: {
      email: `driver-${identity}@example.test`,
      display_name: "Tài xế kiểm thử",
      password: "e2e-driver-password",
    },
  });
  expect(driver.ok()).toBeTruthy();
  const operator = await request.post(`${API_BASE}/api/product/v2/operator/session`, {
    data: { username: "e2e-operator@example.test", password: "e2e-operator-password" },
  });
  expect(operator.ok()).toBeTruthy();
  const driverSession = await driver.json();
  const operatorSession = await operator.json();
  operatorToken = operatorSession.access_token;
  await page.addInitScript(({ storedDriver, operatorToken }) => {
    window.sessionStorage.setItem("p036.driver-session.v2", JSON.stringify(storedDriver));
    window.sessionStorage.setItem("p036_operator_token", operatorToken);
  }, { storedDriver: driverSession, operatorToken: operatorSession.access_token });
});

async function expectNoSeriousAccessibilityViolations(page) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  const blocking = result.violations.filter(({ impact }) => impact === "critical" || impact === "serious");
  expect(blocking).toEqual([]);
}

test("primary Driver and Operator surfaces have no serious accessibility violations", async ({ page }) => {
  for (const route of ["/driver/login", "/operator/login", ...PRIMARY_ROUTES]) {
    await page.goto(route);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expectNoSeriousAccessibilityViolations(page);
  }
});

test("primary surfaces do not overflow at desktop, tablet or mobile widths", async ({ page }) => {
  for (const route of PRIMARY_ROUTES) {
    await page.goto(route);
    for (const viewport of VIEWPORTS) {
      await page.setViewportSize(viewport);
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const dimensions = await page.evaluate(() => ({
        clientWidth: document.documentElement.clientWidth,
        scrollWidth: document.documentElement.scrollWidth,
      }));
      expect(dimensions.scrollWidth, `${route} at ${viewport.width}x${viewport.height}`).toBe(dimensions.clientWidth);
    }
  }
});

test("Driver skip link and primary inputs are keyboard reachable", async ({ page }) => {
  await page.goto("/driver");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Bỏ qua điều hướng" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
  await expect(page.getByLabel("Xe / phiên bản")).toBeEnabled();
  await page.getByLabel("Xe / phiên bản").focus();
  await expect(page.getByLabel("Xe / phiên bản")).toBeFocused();
  await page.getByLabel("Pin hiện tại (%)").focus();
  await expect(page.getByLabel("Pin hiện tại (%)")).toBeFocused();
  const datedDeadline = page.locator('input[type="datetime-local"]');
  await datedDeadline.focus();
  await expect(datedDeadline).toBeFocused();
});

test("Driver registration and Operator login protect both product roles", async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto("/driver");
  await expect(page).toHaveURL(/\/driver\/login/);
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("heading", { name: "Đăng nhập tài xế" })).toBeVisible();
  await page.getByRole("tab", { name: "Đăng ký" }).click();
  await expect(page.getByRole("tab", { name: "Đăng ký" })).toHaveAttribute("aria-selected", "true");
  await page.getByLabel("Tên hiển thị").fill("Tài xế E2E");
  await page.getByLabel("Email").fill(`ui-${Date.now()}@example.test`);
  await page.getByLabel("Mật khẩu").fill("ui-driver-password");
  await page.getByRole("button", { name: "Tạo tài khoản và tiếp tục" }).click();
  await expect(page).toHaveURL(/\/driver$/);
  await expect(page.getByRole("button", { name: "Đăng xuất" })).toBeVisible();

  await page.goto("/operator/login");
  await page.getByLabel("Tài khoản vận hành").fill("e2e-operator@example.test");
  await page.getByLabel("Mật khẩu vận hành").fill("e2e-operator-password");
  await page.getByRole("button", { name: "Vào trung tâm điều phối" }).click();
  await expect(page).toHaveURL(/\/operator\/requests$/);
  await expect(page.getByRole("heading", { name: "Hàng chờ và quyết định vận hành" })).toBeVisible();
  await context.close();
});

test("Operator keeps the latest data visible and reconnects after polling is interrupted", async ({ page }) => {
  await page.goto("/operator/requests");
  await expect(page.getByRole("heading", { name: "Hàng chờ và quyết định vận hành" })).toBeVisible();
  await expect(page.getByText(/^Cập nhật \d{2}:\d{2}$/)).toBeVisible();

  await page.route("**/api/product/v2/operator/**", (route) => route.abort("failed"));
  await expect(page.getByText("Kết nối cập nhật vừa bị gián đoạn; màn hình đang giữ dữ liệu gần nhất.")).toBeVisible({ timeout: 10_000 });

  await page.unroute("**/api/product/v2/operator/**");
  await page.getByRole("button", { name: "Kết nối lại" }).click();
  await expect(page.getByText("Kết nối cập nhật vừa bị gián đoạn; màn hình đang giữ dữ liệu gần nhất.")).toBeHidden();
});

test("durable request detail no longer depends on the legacy simulation snapshot", async ({ page, request }) => {
  const response = await request.get(`${API_BASE}/api/product/v2/operator/requests?compact=true&limit=1`, {
    headers: { Authorization: `Bearer ${operatorToken}` },
  });
  expect(response.ok()).toBeTruthy();
  const [persisted] = (await response.json()).requests || [];
  test.skip(!persisted, "Môi trường chưa có yêu cầu durable để kiểm tra trang chi tiết.");

  let legacySnapshotCalled = false;
  await page.route("**/api/product/snapshot", (route) => {
    legacySnapshotCalled = true;
    return route.abort("failed");
  });
  await page.goto(`/operator/requests/${persisted.request_id}`);
  await expect(page.getByRole("heading", { name: `Yêu cầu #${persisted.request_id.slice(0, 8).toUpperCase()}` })).toBeVisible();
  await expect(page.getByText(persisted.utterance).first()).toBeVisible();
  expect(legacySnapshotCalled).toBe(false);
  await page.setViewportSize({ width: 390, height: 844 });
  const dimensions = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }));
  expect(dimensions.scrollWidth).toBe(dimensions.clientWidth);
});

import { expect, test } from "@playwright/test";

const liveEnabled = process.env.M15_AWS_LIVE === "1";

test.describe("M15 AWS-backed resident smoke", () => {
  test.skip(!liveEnabled, "Set M15_AWS_LIVE=1 for the explicit staging smoke.");

  test("register, create vehicle, use bounded viewport, and restore login", async ({ page }) => {
    const runId = `${Date.now()}-${test.info().project.name}`;
    const account = {
      fullName: "Cư dân M15",
      email: `m15+${runId}@example.com`,
      password: `M15-${crypto.randomUUID()}-aA!`,
    };
    const discoveryResponses = [];

    await page.route("https://api.mapbox.com/**", (route) => {
      if (route.request().url().includes("/styles/v1/")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ version: 8, name: "M15 provider-isolated style", sources: {}, layers: [] }),
        });
      }
      return route.fulfill({ status: 204, body: "" });
    });
    page.on("response", async (response) => {
      if (!response.url().includes("/api/v1/station-discovery?")) return;
      if (response.status() !== 200) return;
      discoveryResponses.push(await response.json());
    });

    await page.goto("/register");
    await page.getByLabel("Họ tên").fill(account.fullName);
    await page.getByLabel("Email").fill(account.email);
    await page.getByLabel("Mật khẩu", { exact: true }).fill(account.password);
    await page.getByLabel("Nhập lại mật khẩu", { exact: true }).fill(account.password);
    await page.getByRole("button", { name: /Đăng ký/ }).click();
    await expect(page).toHaveURL(/\/dashboard$/);

    await page.getByRole("link", { name: "Xe", exact: true }).click();
    await expect(page).toHaveURL(/\/dashboard\/vehicles$/);
    await page.getByRole("button", { name: "+ Thêm xe" }).click();
    await page.getByRole("button", { name: "Lưu xe" }).click();
    await expect(page.getByText("Cư dân M15")).toBeVisible();

    await page.getByRole("link", { name: "Bản đồ", exact: true }).click();
    await expect(page.locator(".mapboxgl-canvas")).toBeVisible();
    await expect.poll(() => discoveryResponses.length, { timeout: 15_000 }).toBeGreaterThan(0);
    const firstPage = discoveryResponses[0];
    expect(firstPage.items.length).toBeLessThanOrEqual(250);
    expect(firstPage.items.length).toBeLessThan(19_181);
    expect(firstPage.items.every((item) => !("chargers" in item))).toBe(true);

    const useVehicle = page.getByRole("button", { name: "Sử dụng xe này" });
    await expect(useVehicle).toBeVisible({ timeout: 10_000 });
    await useVehicle.click();
    await page.getByRole("button", { name: "Mở trợ lý sạc" }).click();
    await page.getByPlaceholder("Nhập yêu cầu sạc…").fill(
      "Xe VF 7 Plus pin 18%, trước 5 rưỡi chiều nay",
    );
    await page.getByRole("button", { name: "Gửi tin nhắn" }).click();
    const assistantReply = page.locator(".message-assistant").last();
    await expect(assistantReply).toBeVisible({ timeout: 45_000 });
    await expect(assistantReply).not.toContainText("Phản hồi chưa hoàn tất");
    await expect(assistantReply).toContainText(/vị trí|khu vực|ở đâu/i);
    await expect(assistantReply).not.toContainText(/mấy giờ|thời gian nào|deadline nào/i);

    await page.getByRole("button", { name: "Đăng xuất" }).click();
    await expect(page).toHaveURL(/\/login$/);
    await page.getByLabel("Email").fill(account.email);
    await page.getByLabel("Mật khẩu", { exact: true }).fill(account.password);
    await page.getByRole("button", { name: /Đăng nhập/ }).click();
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.reload();
    await expect(page.getByRole("link", { name: "Bản đồ", exact: true })).toBeVisible();
  });
});

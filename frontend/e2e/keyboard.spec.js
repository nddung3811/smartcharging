import { expect, test } from "@playwright/test";
import { API_BASE, REQUEST_TEXT, resetProduct } from "./driver-helpers.js";

async function tabUntil(page, { selector, text, withinTestId }, maxTabs = 80) {
  for (let index = 0; index < maxTabs; index += 1) {
    await page.keyboard.press("Tab");
    const matched = await page.evaluate(({ targetSelector, targetText, targetTestId }) => {
      const active = document.activeElement;
      if (!(active instanceof HTMLElement)) return false;
      if (targetSelector && !active.matches(targetSelector)) return false;
      if (targetText && !active.textContent?.includes(targetText)) return false;
      if (targetTestId && !active.closest(`[data-testid="${targetTestId}"]`)) return false;
      return true;
    }, { targetSelector: selector || null, targetText: text || null, targetTestId: withinTestId || null });
    if (matched) return;
  }
  throw new Error(`Keyboard focus did not reach ${selector || text || withinTestId}`);
}

async function expectVisibleFocus(page) {
  const focusStyle = await page.evaluate(() => {
    const active = document.activeElement;
    if (!(active instanceof HTMLElement)) return null;
    const style = getComputedStyle(active);
    return { outlineStyle: style.outlineStyle, outlineWidth: Number.parseFloat(style.outlineWidth) };
  });
  expect(focusStyle?.outlineStyle).not.toBe("none");
  expect(focusStyle?.outlineWidth).toBeGreaterThanOrEqual(3);
}

test.beforeEach(async ({ request }) => {
  await resetProduct(request);
});

test("Driver composer can submit a request and expose its truthful outcome by keyboard", async ({ page }) => {
  await page.goto("/driver");
  await tabUntil(page, { selector: "#driver-message" });
  await expectVisibleFocus(page);
  await page.keyboard.type(REQUEST_TEXT);
  await page.keyboard.press("Enter");

  await expect(page.getByText("Đang đánh giá mạng sạc…")).toBeVisible();
  await expect(page.getByText("Đang đánh giá mạng sạc…")).toHaveCount(0, { timeout: 90_000 });
  await expect(page.getByText("Trợ lý P-036").last()).toBeVisible();
});

test("Driver evidence and verified acceptance are keyboard operable", async ({ page, request, browserName }) => {
  const recommendation = await request.post(`${API_BASE}/api/product/driver/chat`, {
    data: { request_id: "RQ-1042", utterance: REQUEST_TEXT },
  });
  expect(recommendation.ok()).toBeTruthy();
  const result = await recommendation.json();
  expect(result.offers?.length, `${browserName} requires a clean verified recommendation`).toBeGreaterThan(0);

  await page.goto("/driver");

  await expect(page.getByRole("heading", { name: "So sánh phương án hiện tại" })).toBeVisible();
  await tabUntil(page, { selector: "button", text: "Xem chi tiết", withinTestId: "option-station-b" });
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("option-station-b").getByRole("dialog")).toBeVisible();
  await tabUntil(page, { selector: "summary", text: "Xem chi tiết kỹ thuật", withinTestId: "option-station-b" });
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("option-station-b").locator("details")).toHaveAttribute("open", "");

  await tabUntil(page, { selector: 'button[aria-label="Chọn Trạm B"]', withinTestId: "option-station-b" });
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("action-proposal")).toBeVisible();
  await expect(page.getByTestId("rail-driver-choice").getByText("Bạn đã chọn Trạm B", { exact: true })).toBeVisible();
});

test("Operator attention and read-only Copilot are keyboard operable", async ({ page, request }) => {
  const recommendation = await request.post(`${API_BASE}/api/product/driver/chat`, {
    data: { request_id: "RQ-1042", utterance: REQUEST_TEXT },
  });
  expect(recommendation.ok()).toBeTruthy();
  const fault = await request.post(`${API_BASE}/api/product/demo/control`, { data: { action: "fault" } });
  expect(fault.ok()).toBeTruthy();

  await page.goto("/operator");
  await tabUntil(page, { selector: "button", text: "Kiểm tra RQ-1042" });
  await expectVisibleFocus(page);
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("operator-request-detail")).toBeVisible();

  await tabUntil(page, { selector: "#operator-copilot-question" });
  await page.keyboard.type("Tại sao request này bị gián đoạn?");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Hỏi Copilot" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("P-036 Copilot")).toBeVisible();
  await expect(page.getByTestId("operator-copilot")).toContainText("READ-ONLY");
});

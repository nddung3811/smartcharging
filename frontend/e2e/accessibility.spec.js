import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import {
  API_BASE,
  REQUEST_TEXT,
  resetProduct,
  selectStation,
  submitRecommendation,
  triggerFault,
} from "./driver-helpers.js";

function summarize(violations) {
  return violations.map((violation) => ({
    id: violation.id,
    impact: violation.impact,
    help: violation.help,
    targets: violation.nodes.map((node) => node.target.join(" ")),
  }));
}

async function audit(page, label) {
  const result = await new AxeBuilder({ page }).analyze();
  const blocking = result.violations.filter((item) => ["critical", "serious"].includes(item.impact));
  console.log(`[axe:${label}] ${JSON.stringify(summarize(result.violations))}`);
  expect(blocking, `${label} has critical/serious accessibility violations`).toEqual([]);
  return result.violations;
}

test.beforeEach(async ({ request }) => {
  await resetProduct(request);
});

test("Driver empty state has no critical or serious accessibility violations", async ({ page }) => {
  await page.goto("/driver");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await audit(page, "driver-empty");
});

test("Operator clean state has no critical or serious accessibility violations", async ({ page }) => {
  await page.goto("/operator");
  await expect(page.getByTestId("network-now")).toBeVisible();
  await audit(page, "operator-clean");
});

test("Driver Top-K, ActionProposal and fault states have no critical or serious violations", async ({ page }) => {
  await page.goto("/driver");
  await submitRecommendation(page);
  await audit(page, "driver-top-k");
  await selectStation(page, "C");
  await audit(page, "driver-action-proposal");
  await triggerFault(page);
  await audit(page, "driver-fault");
});

test("Operator fault detail and Copilot answer have no critical or serious violations", async ({ page, request }) => {
  const recommendation = await request.post(`${API_BASE}/api/product/driver/chat`, {
    data: { request_id: "RQ-1042", utterance: REQUEST_TEXT },
  });
  expect(recommendation.ok()).toBeTruthy();
  const fault = await request.post(`${API_BASE}/api/product/demo/control`, { data: { action: "fault" } });
  expect(fault.ok()).toBeTruthy();

  await page.goto("/operator");
  await page.getByRole("button", { name: "Kiểm tra RQ-1042" }).first().click();
  await expect(page.getByTestId("operator-request-detail")).toBeVisible();
  await audit(page, "operator-fault-detail");

  const copilot = page.getByTestId("operator-copilot");
  await copilot.locator("#operator-copilot-question").fill("Tại sao request này bị gián đoạn?");
  await copilot.getByRole("button", { name: "Hỏi Copilot" }).click();
  await expect(copilot.getByText("P-036 Copilot")).toBeVisible();
  await audit(page, "operator-copilot-answer");
});

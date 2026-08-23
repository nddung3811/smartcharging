import { expect, test } from "@playwright/test";
import {
  expectCurrentProposalCoherent,
  resetProduct,
  selectStation,
  snapshot,
  submitRecommendation,
  triggerFault,
} from "./driver-helpers";

test.beforeEach(async ({ request }) => {
  await resetProduct(request);
});

async function faultDriverDecision(page, request) {
  await page.goto("/driver");
  await submitRecommendation(page);
  await selectStation(page, "C");
  const oldProposal = (await snapshot(request)).request.proposal;
  await triggerFault(page);
  return oldProposal;
}

test("Operator F — fresh Driver acceptance is reflected with the same station, proposal and source version", async ({ page, request }) => {
  const oldProposal = await faultDriverDecision(page, request);

  await page.goto("/operator");
  await page.getByTestId("attention-charger_fault").getByRole("button", { name: "Kiểm tra RQ-1042" }).click();
  await expect(page.getByTestId("operator-current-proposal")).toHaveCount(0);

  await page.goto("/driver");
  await selectStation(page, "B");
  const recovered = await snapshot(request);
  expectCurrentProposalCoherent(recovered, "station-b");

  await page.goto("/operator");
  await page.getByTestId("attention-charger_fault").getByRole("button", { name: "Kiểm tra RQ-1042" }).click();
  const detail = page.getByTestId("operator-request-detail");
  await expect(page.getByTestId("operator-accepted-station")).toContainText("Trạm sạc B");
  await expect(page.getByTestId("operator-current-proposal")).toContainText("Trạm sạc B");
  await expect(detail).toContainText(recovered.request.proposal.source_version);
  await expect(detail).not.toContainText(oldProposal.proposal_id);
  expect(recovered.request.proposal.source_version).not.toBe(oldProposal.source_version);
});

test("Operator H — reset after cross-role recovery clears current artifacts for both roles", async ({ page, request }) => {
  await faultDriverDecision(page, request);
  await selectStation(page, "B");
  await page.goto("/operator");
  await page.getByTestId("attention-charger_fault").getByRole("button", { name: "Kiểm tra RQ-1042" }).click();
  await expect(page.getByTestId("operator-current-proposal")).toBeVisible();

  const controls = page.getByTestId("operator-demo-controls");
  await controls.locator("summary").click();
  await controls.getByRole("button", { name: "Reset demo" }).click();
  await expect(page.getByTestId("needs-attention")).toContainText("Không có mục cần xử lý ngay.");
  await expect(page.getByTestId("request-detail-empty")).toBeVisible();
  await expect(page.getByTestId("operator-current-proposal")).toHaveCount(0);

  const clean = await snapshot(request);
  expect(clean.request).toBeNull();
  expect(clean.notifications).toEqual([]);
  await page.goto("/driver");
  await expect(page.getByText("Hãy cho mình biết xe, mức pin và thời điểm bạn cần sạc xong")).toBeVisible();
  await expect(page.getByTestId("action-proposal")).toHaveCount(0);
});

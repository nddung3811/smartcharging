import { expect, test } from "@playwright/test";
import {
  resetProduct,
  selectStation,
  snapshot,
  submitRecommendation,
  triggerFault,
} from "./driver-helpers";

test.beforeEach(async ({ request }) => {
  await resetProduct(request);
});

test("Operator A/G — clean workspace shows Network truth and the canonical four-policy evidence", async ({ page }) => {
  await page.goto("/operator");

  await expect(page.getByTestId("needs-attention")).toContainText("Không có mục cần xử lý ngay.");
  await expect(page.getByTestId("network-now")).toContainText("Đồng hồ mô phỏng: 10:14");
  await expect(page.getByTestId("station-station-c")).toContainText("0 / 120 kW");
  await expect(page.getByTestId("request-detail-empty")).toBeVisible();
  await expect(page.getByTestId("operator-current-proposal")).toHaveCount(0);

  const comparison = page.getByTestId("policy-comparison");
  await expect(comparison.getByRole("rowheader", { name: /Trạm gần nhất/ })).toBeVisible();
  await expect(comparison.getByRole("rowheader", { name: /Trạm ít tải nhất/ })).toBeVisible();
  await expect(comparison.getByRole("rowheader", { name: /Hoàn tất sớm nhất/ })).toBeVisible();
  await expect(comparison.getByRole("rowheader", { name: /P-036 tối ưu/ })).toBeVisible();
  await expect(comparison).toContainText("PURE_SYNTHETIC");
  await expect(comparison).toContainText("Cùng cách tính chấp nhận");
  await expect(comparison).not.toContainText("P-036 luôn thắng");
});

test("Operator B/C/D/E — Driver fault appears with current session, correlated authorities and read-only Copilot evidence", async ({ page, request }) => {
  await page.goto("/driver");
  await submitRecommendation(page);
  await selectStation(page, "C");
  const beforeFault = await snapshot(request);
  const oldProposalId = beforeFault.request.proposal.proposal_id;
  await triggerFault(page);
  const faultState = await snapshot(request);

  await page.goto("/operator");
  const attention = page.getByTestId("attention-charger_fault");
  await expect(attention).toContainText(faultState.notifications[0].request_id);
  await expect(attention).toContainText("C-02");
  await expect(attention).toContainText("Trạm sạc C");
  await expect(page.getByTestId("station-station-c")).toContainText("Lỗi");
  await expect(page.getByTestId("station-station-c")).toContainText("RQ-1042");

  await attention.getByRole("button", { name: "Kiểm tra RQ-1042" }).click();
  const detail = page.getByTestId("operator-request-detail");
  await expect(detail).toContainText("Bị gián đoạn do lỗi");
  await expect(detail).toContainText("18 kWh");
  await expect(detail).toContainText("18:30");
  await expect(page.getByTestId("operator-current-proposal")).toHaveCount(0);
  await expect(detail).not.toContainText(oldProposalId);

  const timeline = page.getByTestId("operator-timeline");
  await expect(timeline.getByTestId("timeline-charger_faulted")).toContainText("Vận hành");
  await expect(timeline.getByTestId("timeline-disrupted")).toContainText("Quy trình");
  await expect(timeline.getByTestId("timeline-verified_alternative")).toContainText("Kiểm chứng");

  const copilot = page.getByTestId("operator-copilot");
  await expect(copilot).toContainText("CHỈ ĐỌC");
  await copilot.locator("#operator-copilot-question").fill("Tại sao request này bị gián đoạn?");
  await copilot.getByRole("button", { name: "Hỏi trợ lý" }).click();
  await expect(copilot.getByText("Trợ lý P-036")).toBeVisible();
  await expect(copilot).toContainText("Bộ sạc gặp lỗi");
  await expect(copilot).toContainText(/gián đoạn/i);
  await expect(copilot.getByRole("button", { name: /reserve|commit|move|release/i })).toHaveCount(0);
});

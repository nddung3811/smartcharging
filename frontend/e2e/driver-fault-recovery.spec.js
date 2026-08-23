import { expect, test } from "@playwright/test";
import {
  API_BASE,
  ensureDemoControlsOpen,
  expectCurrentProposalCoherent,
  resetProduct,
  selectStation,
  snapshot,
  submitRecommendation,
  triggerFault,
} from "./driver-helpers";

test.beforeEach(async ({ page, request }) => {
  await resetProduct(request);
  await page.goto("/driver");
});

async function prepareFaultableDecision(page, request) {
  await submitRecommendation(page);
  await selectStation(page, "C");
  const before = await snapshot(request);
  return { proposal: before.request.proposal, offerIds: before.offers.map((offer) => offer.offer_id) };
}

test("C — fault invalidates the old acceptance and ActionProposal", async ({ page, request }) => {
  const old = await prepareFaultableDecision(page, request);
  await triggerFault(page);

  const state = await snapshot(request);
  expect(state.mode).toBe("fault");
  expect(state.request.accepted_station_id).toBeNull();
  expect(state.request.proposal).toBeNull();
  expect(state.request.current_workflow.stage).toBe("FRESH_ACCEPTANCE_REQUIRED");
  expect(state.offers.every((offer) => !old.offerIds.includes(offer.offer_id))).toBe(true);
  await expect(page.getByTestId("action-proposal")).toHaveCount(0);
  await expect(page.getByTestId("affected-session")).toContainText("Bị gián đoạn do lỗi");
  await expect(page.getByTestId("affected-session")).toContainText("18 kWh");
});

test("D — fault reroute requires fresh acceptance and creates a proposal on fresh evidence", async ({ page, request }) => {
  const old = await prepareFaultableDecision(page, request);
  await triggerFault(page);
  const reroute = await snapshot(request);
  expect(reroute.offers).toHaveLength(2);
  expect(reroute.offers.every((offer) => offer.source_version !== old.proposal.source_version)).toBe(true);
  await expect(page.getByTestId("decision-rail")).toHaveAttribute("data-variant", "recovery");
  await expect(page.getByTestId("rail-fresh-acceptance")).toHaveAttribute("data-state", "pending");

  await selectStation(page, "B");
  const recovered = await snapshot(request);
  expectCurrentProposalCoherent(recovered, "station-b");
  expect(recovered.request.proposal.proposal_id).not.toBe(old.proposal.proposal_id);
  expect(recovered.request.proposal.source_version).not.toBe(old.proposal.source_version);
  await expect(page.getByTestId("rail-new-action-proposal")).toHaveAttribute("data-state", "passed");

  const repeated = await request.post(`${API_BASE}/api/product/demo/control`, { data: { action: "fault" } });
  expect(repeated.ok()).toBeTruthy();
  const repeatedState = await repeated.json();
  expect(repeatedState.request.proposal.proposal_id).toBe(recovered.request.proposal.proposal_id);
  expect(new Set(repeatedState.notifications.map((item) => item.id)).size).toBe(repeatedState.notifications.length);
});

test("E — reset after fault restores the clean Driver state", async ({ page, request }) => {
  await prepareFaultableDecision(page, request);
  await triggerFault(page);
  const controls = page.getByTestId("demo-controls");
  await ensureDemoControlsOpen(controls);
  await controls.getByRole("button", { name: "Đặt lại dữ liệu thử nghiệm" }).click();

  await expect(page.getByText("Hãy cho mình biết xe, mức pin và thời điểm bạn cần sạc xong")).toBeVisible();
  await expect(page.getByTestId("fault-notice")).toHaveCount(0);
  await expect(page.getByTestId("action-proposal")).toHaveCount(0);
  await expect(page.getByTestId("option-station-b")).toHaveCount(0);
  const clean = await snapshot(request);
  expect(clean.request).toBeNull();
  expect(clean.offers).toEqual([]);
  expect(clean.notifications).toEqual([]);
});

test("F — reset makes the happy path repeatable without state leakage", async ({ page, request }) => {
  await submitRecommendation(page);
  await selectStation(page, "B");
  const first = await snapshot(request);

  const controls = page.getByTestId("demo-controls");
  await ensureDemoControlsOpen(controls);
  await controls.getByRole("button", { name: "Đặt lại dữ liệu thử nghiệm" }).click();
  await submitRecommendation(page);
  await selectStation(page, "C");
  const second = await snapshot(request);

  expectCurrentProposalCoherent(second, "station-c");
  expect(second.request.proposal.proposal_id).not.toBe(first.request.proposal.proposal_id);
  expect(second.notifications).toEqual([]);
  expect(second.events.filter((event) => event.type === "ACTION_PROPOSAL_READY")).toHaveLength(1);
});

import { expect, test } from "@playwright/test";
import {
  API_BASE,
  expectCurrentProposalCoherent,
  resetProduct,
  selectStation,
  snapshot,
  submitRecommendation,
  triggerFault,
} from "./driver-helpers";
import { copilotAnswer } from "../lib/copy";
import { formatDriverMoney } from "../lib/driver-view-model.mjs";
import { copilotEvidenceRefs } from "../lib/operator-view-model.mjs";

test.setTimeout(600_000);

test.beforeEach(async ({ request }, testInfo) => {
  console.log(`[final-acceptance] attempt=${testInfo.retry + 1}`);
  await resetProduct(request);
});

function requestEventTypes(state, requestId) {
  return state.events
    .filter((event) => event.request_id === requestId)
    .map((event) => event.type);
}

function minuteLabel(minute) {
  const hours = Math.floor(minute / 60);
  const minutes = minute % 60;
  return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`;
}

async function expectOfferEvidence(page, offer) {
  const card = page.getByTestId(`option-${offer.station_id}`);
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Xem chi tiết" }).click();
  const dialog = card.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Đã kiểm tra khả năng phục vụ");

  for (const field of ["charger_id", "connector"]) {
    if (offer[field] !== null && offer[field] !== undefined) {
      await expect(dialog).toContainText(String(offer[field]));
    }
  }
  expect(offer.travel_minutes, "travel_minutes must come from the Product offer").not.toBeUndefined();
  if (offer.travel_minutes !== null) await expect(card).toContainText(`${offer.travel_minutes} phút`);
  for (const field of ["arrival_minute", "charging_start_minute", "completion_minute"]) {
    expect(offer[field], `${field} must come from the Product offer`).not.toBeUndefined();
    if (offer[field] !== null) await expect(dialog).toContainText(minuteLabel(offer[field]));
  }

  const evidence = dialog.locator("details").first();
  await evidence.locator("summary").click();
  for (const field of ["optimization_status", "verification_status", "highest_proven_stage", "source_version"]) {
    if (offer[field] !== null && offer[field] !== undefined) {
      await expect(evidence).toContainText(String(offer[field]));
    }
  }

  const economic = offer.economic;
  if (economic?.availability === "EVALUATED") {
    expect(economic.estimated_procurement_cost).not.toBeNull();
    expect(economic.currency).not.toBeNull();
    expect(economic.provenance).not.toBeNull();
    expect(economic.proof_state).not.toBeNull();
    await expect(dialog).toContainText(formatDriverMoney(economic.estimated_procurement_cost, economic.currency));
    if (economic.currency === "VND") await expect(card).not.toContainText(`${economic.estimated_procurement_cost} VND`);
  } else {
    await expect(card).not.toContainText(/(?:^|\s)0(?:\.0+)?\s+[A-Z_]+/);
  }
  await dialog.getByRole("button", { name: /Đóng chi tiết/ }).click();
}

test("P-036 final UI acceptance — Driver decision, fault recovery, Operator evidence, reset and repeat", async ({ page, request }, testInfo) => {
  const evidence = { attempt: testInfo.retry + 1 };

  await test.step("clean Driver state", async () => {
    await page.goto("/driver");
    await expect(page.locator("#driver-message")).toBeVisible();
    await expect(page.getByText("Hãy cho mình biết xe, mức pin và thời điểm bạn cần sạc xong")).toBeVisible();
    await expect(page.locator("details").filter({ hasText: "Nhập nhanh bằng biểu mẫu" })).not.toHaveAttribute("open", "");
    await expect(page.getByTestId("action-proposal")).toHaveCount(0);
    await expect(page.getByTestId("fault-notice")).toHaveCount(0);
    const clean = await snapshot(request);
    expect(clean.request).toBeNull();
    expect(clean.offers).toEqual([]);
    expect(clean.notifications).toEqual([]);
  });

  let initial;
  let selectedOffer;
  let oldProposal;
  await test.step("natural-language recommendation, evidence, economics and Why", async () => {
    await submitRecommendation(page);
    initial = await snapshot(request);
    evidence.requestId = initial.request.request_id;
    expect(initial.request).not.toBeNull();
    expect(initial.offers.length).toBeGreaterThanOrEqual(2);
    expect(initial.offers.every((offer) => offer.status === "VERIFIED_FEASIBLE")).toBe(true);

    selectedOffer = initial.offers.find((offer) => offer.station_id === "station-c");
    expect(selectedOffer).toBeTruthy();
    evidence.initialSource = selectedOffer.source_version;
    evidence.initialOfferIds = initial.offers.map((offer) => offer.offer_id);
    await expectOfferEvidence(page, selectedOffer);

    const offerIdsBeforeWhy = initial.offers.map((offer) => offer.offer_id);
    const card = page.getByTestId("option-station-c");
    await card.getByRole("button", { name: "Xem chi tiết" }).click();
    await card.getByRole("dialog").getByRole("button", { name: "Tại sao phương án này?" }).click();
    await expect(page.getByText(/Trạm C đã được kiểm tra khả năng phục vụ/)).toBeVisible();
    const afterWhy = await snapshot(request);
    expect(afterWhy.request.request_id).toBe(initial.request.request_id);
    expect(afterWhy.offers.map((offer) => offer.offer_id)).toEqual(offerIdsBeforeWhy);
  });

  await test.step("explicit acceptance, latest-state revalidation and non-binding proposal", async () => {
    await selectStation(page, "C");
    const accepted = await snapshot(request);
    expectCurrentProposalCoherent(accepted, "station-c");
    expect(accepted.request.current_workflow.stage).toBe("ACTION_PROPOSAL_READY");
    expect(accepted.request.workflow_steps.map((step) => step.stage)).toEqual(expect.arrayContaining([
      "EXPLICIT_ACCEPTANCE",
      "CHECKING_LATEST_STATE",
      "VERIFIED_AFTER_REVALIDATION",
      "ACTION_PROPOSAL_READY",
    ]));
    expect(accepted.request.proposal.source_version).toBe(selectedOffer.source_version);
    expect(accepted.request.proposal.non_binding).toBe(true);
    oldProposal = accepted.request.proposal;
    evidence.oldProposalId = oldProposal.proposal_id;
    await expect(page.getByTestId("rail-driver-choice")).toHaveAttribute("data-state", "passed");
    await expect(page.getByTestId("rail-latest-state")).toHaveAttribute("data-state", "passed");
    await expect(page.getByTestId("action-proposal")).toContainText("Phương án này chưa giữ chỗ");
    await expect(page.getByText("Đặt chỗ thành công")).toHaveCount(0);
    await expect(page.getByText("Đã commit phiên sạc")).toHaveCount(0);
  });

  let faultState;
  await test.step("Runtime fault invalidates old decision and publishes fresh verified alternatives", async () => {
    await triggerFault(page);
    faultState = await snapshot(request);
    evidence.faultSources = [...new Set(faultState.offers.map((offer) => offer.source_version))];
    expect(faultState.mode).toBe("fault");
    expect(faultState.request.accepted_station_id).toBeNull();
    expect(faultState.request.proposal).toBeNull();
    expect(faultState.request.current_workflow.stage).toBe("FRESH_ACCEPTANCE_REQUIRED");
    expect(faultState.offers.length).toBeGreaterThan(0);
    expect(faultState.offers.every((offer) => offer.status === "VERIFIED_FEASIBLE")).toBe(true);
    expect(faultState.offers.every((offer) => !evidence.initialOfferIds.includes(offer.offer_id))).toBe(true);
    expect(faultState.offers.every((offer) => offer.source_version !== oldProposal.source_version)).toBe(true);
    expect(requestEventTypes(faultState, evidence.requestId)).toEqual(expect.arrayContaining([
      "CHARGER_FAULTED",
      "DISRUPTED",
      "VERIFIED_ALTERNATIVE",
    ]));
    await expect(page.getByTestId("action-proposal")).toHaveCount(0);
    await expect(page.getByTestId("affected-session")).toContainText("Bị gián đoạn do lỗi");
    const affected = faultState.stations.flatMap((station) => station.affected_work || [])
      .find((work) => work.request_id === evidence.requestId);
    expect(affected).toBeTruthy();
    const affectedSession = page.getByTestId("affected-session");
    if (affected.remaining_energy_kwh !== null && affected.remaining_energy_kwh !== undefined) {
      await expect(affectedSession).toContainText(String(affected.remaining_energy_kwh));
    }
    if (affected.energy_deadline_minute !== null && affected.energy_deadline_minute !== undefined) {
      await expect(affectedSession).toContainText(minuteLabel(affected.energy_deadline_minute));
    }
    if (affected.earliest_start_minute !== null && affected.earliest_start_minute !== undefined) {
      await expect(affectedSession).toContainText(minuteLabel(affected.earliest_start_minute));
    }
  });

  let recovered;
  await test.step("fresh Driver acceptance creates a new proposal on fresh evidence", async () => {
    expect(faultState.request.accepted_station_id).toBeNull();
    await expect(page.getByTestId("rail-fresh-acceptance")).toHaveAttribute("data-state", "pending");
    await selectStation(page, "B");
    recovered = await snapshot(request);
    expectCurrentProposalCoherent(recovered, "station-b");
    expect(recovered.request.proposal.proposal_id).not.toBe(oldProposal.proposal_id);
    expect(recovered.request.proposal.source_version).not.toBe(oldProposal.source_version);
    expect(recovered.request.proposal.request_id).toBe(evidence.requestId);
    evidence.freshStation = recovered.request.accepted_station_id;
    evidence.freshProposalId = recovered.request.proposal.proposal_id;
    evidence.freshSource = recovered.request.proposal.source_version;
    await expect(page.getByTestId("rail-new-action-proposal")).toHaveAttribute("data-state", "passed");
  });

  let operatorState;
  await test.step("Operator observes the same incident, state, timeline, Copilot evidence and four policies", async () => {
    await page.goto("/operator");
    operatorState = await snapshot(request);
    expect(operatorState.request.request_id).toBe(recovered.request.request_id);
    expect(operatorState.request.accepted_station_id).toBe(recovered.request.accepted_station_id);
    expect(operatorState.request.proposal.station_id).toBe(recovered.request.proposal.station_id);
    expect(operatorState.request.proposal.source_version).toBe(recovered.request.proposal.source_version);

    const notification = operatorState.notifications.find((item) => item.request_id === evidence.requestId);
    expect(notification).toBeTruthy();
    const attention = page.getByTestId("attention-charger_fault");
    await expect(attention).toContainText(notification.request_id);
    await expect(attention).toContainText("C-02");
    await expect(page.getByTestId("station-station-c")).toContainText("Lỗi");
    const stationC = operatorState.stations.find((station) => station.id === "station-c");
    await expect(page.getByTestId("network-now")).toContainText(minuteLabel(stationC.current_minute));
    await expect(page.getByTestId("station-station-c")).toContainText(String(stationC.site_power.current_load_kw));
    await expect(page.getByTestId("station-station-c")).toContainText(String(stationC.site_power.capacity_kw));

    await attention.getByRole("button", { name: `Kiểm tra ${evidence.requestId}` }).click();
    const detail = page.getByTestId("operator-request-detail");
    await expect(detail).toContainText(evidence.requestId);
    await expect(page.getByTestId("operator-accepted-station")).toContainText("Trạm sạc B");
    await expect(page.getByTestId("operator-current-proposal")).toContainText("Trạm sạc B");
    await expect(detail).toContainText(evidence.freshSource);
    await expect(detail).toContainText("ACTION_PROPOSAL_READY");
    await expect(detail).not.toContainText(evidence.oldProposalId);
    await expect(page.getByTestId("operator-affected-work")).toContainText("DISRUPTED");

    const actualTimelineEvents = operatorState.events.filter((event) => event.request_id === evidence.requestId);
    for (const event of actualTimelineEvents.filter((event) => ["RUNTIME", "VERIFIER", "WORKFLOW"].includes(event.source))) {
      await expect(page.getByTestId(`timeline-${event.type.toLowerCase()}`).first()).toBeVisible();
    }

    const copilot = page.getByTestId("operator-copilot");
    await expect(copilot).toContainText("READ-ONLY");
    const responsePromise = page.waitForResponse((response) => (
      response.url().endsWith("/api/product/operator/copilot") && response.request().method() === "POST"
    ));
    await copilot.locator("#operator-copilot-question").fill("Tại sao request này bị gián đoạn?");
    await copilot.getByRole("button", { name: "Hỏi Copilot" }).click();
    const copilotResponse = await responsePromise;
    expect(copilotResponse.ok()).toBe(true);
    const copilotPayload = await copilotResponse.json();
    expect(copilotPayload.mutated_runtime).toBe(false);
    expect(copilotPayload.evidence.length).toBeGreaterThan(0);
    await expect(copilot).toContainText(copilotAnswer(copilotPayload.answer));
    const presentedRefs = copilotEvidenceRefs(copilotPayload, operatorState, evidence.requestId);
    expect(presentedRefs).toHaveLength(copilotPayload.evidence.length);
    for (const ref of presentedRefs) {
      await expect(copilot).toContainText(ref.authority);
      await expect(copilot).toContainText(ref.label);
    }
    // AGENT is an explanation authority, but the Product snapshot may correctly
    // have no AGENT event for this request (Copilot remains read-only and is
    // not a source-of-record event). Assert the timeline only when Product
    // actually emitted that correlated event.
    const agentTimelineEvent = operatorState.events.find(
      (event) => event.request_id === evidence.requestId && event.source === "AGENT",
    );
    if (agentTimelineEvent) {
      await expect(page.getByTestId(`timeline-${agentTimelineEvent.type.toLowerCase()}`)).toContainText("AGENT");
    }
    await expect(copilot.getByRole("button", { name: /reserve|commit|move|release/i })).toHaveCount(0);

    const comparisonResponse = await request.get(`${API_BASE}/api/product/comparison`);
    expect(comparisonResponse.ok()).toBe(true);
    const comparison = await comparisonResponse.json();
    expect(comparison.same_workload).toBe(true);
    expect(comparison.same_constraints).toBe(true);
    expect(comparison.same_acceptance_semantics).toBe(true);
    expect(comparison.same_denominator).not.toBeNull();
    expect(comparison.results.map((row) => row.policy).sort()).toEqual([
      "EARLIEST_COMPLETION",
      "LEAST_LOADED",
      "NEAREST_STATION",
      "P036_OPTIMIZED",
    ]);
    const table = page.getByTestId("policy-comparison");
    for (const row of comparison.results) {
      await expect(table).toContainText(row.policy);
      await expect(table).toContainText(String(row.average_wait_minutes));
      await expect(table).toContainText(String(row.unserved_rate));
      await expect(table).toContainText(String(row.hard_constraint_violations));
    }
    await expect(table).toContainText(String(comparison.provenance));
    await expect(table).toContainText("Cùng workload");
    await expect(table).toContainText("Cùng constraints");
    await expect(table).toContainText("Cùng cách tính chấp nhận");
    await expect(table).toContainText(String(comparison.same_denominator));
  });

  await test.step("Driver and Operator remain coherent before canonical reset", async () => {
    await page.goto("/driver");
    await expect(page.getByTestId("option-station-b")).toHaveAttribute("aria-current", "true");
    await expect(page.getByTestId("action-proposal")).toContainText(evidence.freshSource);
    const driverState = await snapshot(request);
    expect(driverState.request.request_id).toBe(operatorState.request.request_id);
    expect(driverState.request.accepted_station_id).toBe(operatorState.request.accepted_station_id);
    expect(driverState.request.proposal.station_id).toBe(operatorState.request.proposal.station_id);
    expect(driverState.request.proposal.source_version).toBe(operatorState.request.proposal.source_version);
    expect(driverState.request.current_workflow.stage).toBe(operatorState.request.current_workflow.stage);
  });

  let resetState;
  await test.step("Product reset cleans both roles", async () => {
    resetState = await resetProduct(request);
    expect(resetState.request).toBeNull();
    expect(resetState.offers).toEqual([]);
    expect(resetState.notifications).toEqual([]);
    await page.goto("/driver");
    await expect(page.getByText("Hãy cho mình biết xe, mức pin và thời điểm bạn cần sạc xong")).toBeVisible();
    await expect(page.getByTestId("action-proposal")).toHaveCount(0);
    await expect(page.getByTestId("fault-notice")).toHaveCount(0);
    await page.goto("/operator");
    await expect(page.getByTestId("needs-attention")).toContainText("Không có mục cần xử lý ngay.");
    await expect(page.getByTestId("request-detail-empty")).toBeVisible();
    await expect(page.getByTestId("operator-current-proposal")).toHaveCount(0);
  });

  await test.step("happy path repeats without stale or duplicate artifacts", async () => {
    await page.goto("/driver");
    await submitRecommendation(page);
    await selectStation(page, "B");
    const repeated = await snapshot(request);
    expectCurrentProposalCoherent(repeated, "station-b");
    expect(repeated.request.proposal.proposal_id).not.toBe(oldProposal.proposal_id);
    expect(repeated.request.proposal.proposal_id).not.toBe(recovered.request.proposal.proposal_id);
    expect(repeated.notifications).toEqual([]);
    expect(repeated.events.filter((event) => event.type === "ACTION_PROPOSAL_READY")).toHaveLength(1);
    expect(new Set(repeated.events.map((event) => event.id)).size).toBe(repeated.events.length);
    evidence.repeatProposalId = repeated.request.proposal.proposal_id;
    evidence.repeatSource = repeated.request.proposal.source_version;
  });

  await testInfo.attach("acceptance-evidence.json", {
    body: JSON.stringify(evidence, null, 2),
    contentType: "application/json",
  });
  console.log(`[final-acceptance-evidence] ${JSON.stringify(evidence)}`);
});

import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import {
  agentMessageForResponse,
  buildStructuredUtterance,
  currentOffersFromResponse,
  currentProposalState,
  affectedSessionFromSnapshot,
  economicEvidence,
  evidenceSourceLabel,
  formatDriverMoney,
  formatDriverNumber,
  formatMinute,
  formatTravel,
  googleMapsDirectionsUrl,
  isOfferSelectable,
  normalizeWhyUtterance,
  offerStatusMeta,
  proofStateLabel,
  productResponseKind,
  recoveryDecisionRail,
  runtimePhaseLabel,
  serviceStatusLabel,
  verifiedDecisionRail,
} from "../lib/driver-view-model.mjs";

const verifiedOffer = {
  offer_id: "station-b:version-2",
  station_id: "station-b",
  status: "VERIFIED_FEASIBLE",
  travel_minutes: 5,
  arrival_minute: 619,
  charging_start_minute: 619,
  completion_minute: 644,
  charger_id: "B-01",
  connector: "CCS2",
  optimization_status: "OPTIMAL",
  verification_status: "PASS",
  highest_proven_stage: "CANONICAL_SOLUTION",
  source_version: "version-2",
  economic: {
    availability: "EVALUATED",
    estimated_procurement_cost: "2.000",
    currency: "TEST_CURRENCY",
    economic_rank: 1,
    ranking_applied: true,
    provenance: "PURE_SYNTHETIC",
    proof_state: "EVIDENCE_ONLY",
  },
};

test("structured form synthesizes the same natural-language request path", () => {
  assert.equal(
    buildStructuredUtterance({ energy: "20", deadline: "18:00", connector: "CCS2", preference: "ANY", station: "station-c" }),
    "I need 20 kWh before 18:00, CCS2.",
  );
  assert.match(
    buildStructuredUtterance({ energy: "20", deadline: "18:00", connector: "CCS2", preference: "PREFER", station: "station-c" }),
    /prefer Trạm C/,
  );
  assert.match(
    buildStructuredUtterance({ energy: "20", deadline: "18:00", connector: "CCS2", preference: "ONLY", station: "station-c" }),
    /only Trạm C/,
  );
});

test("short Why input is normalized for the backend station parser", () => {
  assert.equal(normalizeWhyUtterance("Tại sao B?"), "Tại sao Trạm B?");
  assert.equal(normalizeWhyUtterance("Why station-b?"), "Why station-b?");
});

test("current offers always come from the current Product response", () => {
  assert.deepEqual(currentOffersFromResponse({ offers: [verifiedOffer] }), [verifiedOffer]);
  assert.deepEqual(
    currentOffersFromResponse({ request: { current_verified_alternatives: [verifiedOffer] } }),
    [verifiedOffer],
  );
  assert.deepEqual(currentOffersFromResponse({ request: { status: "SAFE_FAILURE" } }), []);
});

test("verified, infeasible and unresolved semantics stay distinct", () => {
  assert.equal(offerStatusMeta("VERIFIED_FEASIBLE").label, "Đã kiểm tra khả năng phục vụ");
  assert.equal(offerStatusMeta("PROVEN_INFEASIBLE").label, "Đã chứng minh không khả thi");
  assert.equal(offerStatusMeta("UNRESOLVED").label, "Chưa đủ bằng chứng");
  assert.equal(isOfferSelectable(verifiedOffer), true);
  assert.equal(isOfferSelectable({ status: "PROVEN_INFEASIBLE" }), false);
  assert.equal(isOfferSelectable({ status: "UNRESOLVED" }), false);
  assert.match(offerStatusMeta("UNRESOLVED").description, /không có nghĩa/);
  assert.equal(offerStatusMeta("UNKNOWN_INTERNAL_STATUS").label, "Đang cập nhật khả năng phục vụ");
});

test("evidence fields and time values remain canonical", () => {
  assert.equal(verifiedOffer.optimization_status, "OPTIMAL");
  assert.equal(verifiedOffer.verification_status, "PASS");
  assert.equal(verifiedOffer.highest_proven_stage, "CANONICAL_SOLUTION");
  assert.equal(verifiedOffer.source_version, "version-2");
  assert.equal(formatMinute(verifiedOffer.completion_minute), "10:44");
  assert.equal(formatMinute(null), null);
  assert.equal(formatTravel(5), "Khoảng 5 phút di chuyển");
  assert.equal(evidenceSourceLabel("PURE_SYNTHETIC"), "Dữ liệu mô phỏng");
  assert.equal(proofStateLabel("EVIDENCE_ONLY"), "Chỉ dựa trên bằng chứng đã ghi nhận");
  assert.equal(runtimePhaseLabel("BLOCKED_BY_FAULT"), "Bị gián đoạn do lỗi");
  assert.equal(serviceStatusLabel("DISRUPTED"), "Bị gián đoạn");
});

test("economics renders only evaluated non-missing backend evidence", () => {
  assert.deepEqual(economicEvidence(verifiedOffer), {
    cost: "2.000",
    currency: "TEST_CURRENCY",
    rank: 1,
    rankingApplied: true,
    provenance: "PURE_SYNTHETIC",
    proofState: "EVIDENCE_ONLY",
  });
  assert.equal(economicEvidence({ economic: { availability: "UNAVAILABLE" } }), null);
  assert.equal(economicEvidence({ economic: { availability: "EVALUATED", estimated_procurement_cost: null, currency: null } }), null);
});

test("clarification and safe failure produce conversational copy without offers", () => {
  const clarification = {
    request: { status: "CLARIFICATION_REQUIRED", current_verified_alternatives: [], proposal: null },
    offers: [],
    clarification: "What completion deadline should be used?",
    clarification_fields: ["energy_deadline_minute"],
  };
  const safeFailure = {
    request: { status: "SAFE_FAILURE", current_verified_alternatives: [], proposal: null },
    offers: [],
  };
  assert.equal(productResponseKind(clarification), "clarification");
  assert.match(agentMessageForResponse(clarification, []), /ngày giờ cần sạc xong/);
  assert.match(agentMessageForResponse(clarification, []), /đã ghi nhớ/i);
  assert.doesNotMatch(agentMessageForResponse(clarification, []), /What completion deadline/);
  assert.match(agentMessageForResponse(clarification), /cho mình biết thêm/i);
  assert.deepEqual(currentOffersFromResponse(clarification), []);
  assert.equal(productResponseKind(safeFailure), "safe-failure");
  assert.match(agentMessageForResponse(safeFailure), /chưa có phương án đủ bằng chứng/i);
  assert.deepEqual(currentOffersFromResponse(safeFailure), []);

  const provenInfeasible = {
    verdict: "PROVEN_INFEASIBLE",
    offers: [],
    request: { status: "OPTIONS_AVAILABLE", current_verified_alternatives: [] },
    reply: "raw diagnostic",
  };
  assert.equal(productResponseKind(provenInfeasible), "safe-failure");
  assert.match(agentMessageForResponse(provenInfeasible, []), /đã được chứng minh không đáp ứng/i);
  assert.doesNotMatch(agentMessageForResponse(provenInfeasible, []), /raw diagnostic/i);

  const unresolved = {
    verdict: "UNRESOLVED",
    offers: [],
    request: { status: "OPTIONS_AVAILABLE", current_verified_alternatives: [] },
  };
  assert.equal(productResponseKind(unresolved), "safe-failure");
  assert.match(agentMessageForResponse(unresolved, []), /không có nghĩa.*đã được chứng minh không khả thi/i);
});

test("Driver source contains primary chat, truthful loading, error and accessible disclosures", async () => {
  const page = await readFile(new URL("../app/driver/page.js", import.meta.url), "utf8");
  const components = await readFile(new URL("../components/driver/DriverCore.js", import.meta.url), "utf8");
  assert.match(page, /ConversationPanel/);
  assert.match(page, /clearedBusinessState/);
  assert.match(components, /Đang đánh giá mạng sạc/);
  assert.match(components, /Không thể kết nối tới dịch vụ P-036/);
  assert.match(components, /<details/);
  assert.match(components, /aria-live="polite"/);
});

test("verified decision rail separates Driver choice from latest-state revalidation", () => {
  const review = {
    request_id: "RQ-1042",
    current_workflow: { stage: "REVIEW_OPTIONS" },
    workflow_steps: [
      { stage: "REVIEW_OPTIONS", status: "current" },
      { stage: "EXPLICIT_ACCEPTANCE", status: "next" },
      { stage: "CHECKING_LATEST_STATE", status: "upcoming" },
    ],
  };
  const pending = verifiedDecisionRail(review, [verifiedOffer], null, null);
  assert.equal(pending.find((step) => step.stage === "VERIFIER").status, "passed");
  assert.equal(pending.find((step) => step.stage === "DRIVER CHOICE").status, "pending");
  assert.equal(pending.find((step) => step.stage === "LATEST STATE").status, "pending");

  const running = verifiedDecisionRail(review, [verifiedOffer], "acceptance", "station-b");
  assert.equal(running.find((step) => step.stage === "DRIVER CHOICE").status, "running");
  assert.equal(running.find((step) => step.stage === "LATEST STATE").status, "running");
});

test("ActionProposal is current only for the accepted station and exact offer source", () => {
  const request = {
    request_id: "RQ-1042",
    status: "ACTION_PROPOSAL_READY",
    accepted_station_id: "station-b",
    current_workflow: { stage: "ACTION_PROPOSAL_READY" },
    proposal: {
      request_id: "RQ-1042",
      station_id: "station-b",
      source_version: "version-2",
      non_binding: true,
    },
  };
  assert.equal(currentProposalState(request, [verifiedOffer]).state, "current");
  assert.equal(
    currentProposalState({ ...request, proposal: { ...request.proposal, source_version: "version-1" } }, [verifiedOffer]).state,
    "invalidated",
  );
  assert.equal(currentProposalState({ ...request, accepted_station_id: null }, [verifiedOffer]).state, "invalidated");
});

test("recovery rail requires fresh acceptance before revalidation and new proposal", () => {
  const snapshot = { mode: "fault" };
  const request = {
    request_id: "RQ-1042",
    status: "RECOVERY_REQUIRED",
    accepted_station_id: null,
    proposal: null,
    current_workflow: { stage: "FRESH_ACCEPTANCE_REQUIRED" },
    current_operational_state: { service_status: "DISRUPTED" },
  };
  const rail = recoveryDecisionRail(snapshot, request, [verifiedOffer]);
  assert.equal(rail.find((step) => step.stage === "FAULT").status, "passed");
  assert.equal(rail.find((step) => step.stage === "VERIFIED").status, "passed");
  assert.equal(rail.find((step) => step.stage === "FRESH ACCEPTANCE").status, "pending");
  assert.equal(rail.find((step) => step.stage === "NEW ACTION PROPOSAL").status, "pending");
});

test("affected session mapping uses Product runtime fields without deriving charging progress", () => {
  const session = affectedSessionFromSnapshot({
    stations: [{
      id: "station-c",
      current_minute: 615,
      affected_work: [{
        request_id: "RQ-1042",
        phase: "BLOCKED_BY_FAULT",
        service_status: "DISRUPTED",
        charger_id: "C-02",
        remaining_energy_kwh: 18,
        energy_deadline_minute: 1110,
        earliest_start_minute: 614,
      }],
      chargers: [{ id: "C-02", status: "FAULTED" }],
    }],
  }, "RQ-1042");
  assert.deepEqual(session, {
    request_id: "RQ-1042",
    phase: "BLOCKED_BY_FAULT",
    service_status: "DISRUPTED",
    charger_id: "C-02",
    remaining_energy_kwh: 18,
    energy_deadline_minute: 1110,
    earliest_start_minute: 614,
    station_id: "station-c",
    current_minute: 615,
    charger_status: "FAULTED",
  });
  assert.equal("battery_percent" in session, false);
});

test("acceptance conversation uses grounded workflow copy instead of raw diagnostic payload", () => {
  const result = {
    request: {
      proposal: { station_id: "station-b" },
      current_verified_alternatives: [verifiedOffer],
    },
    outcome: {
      reply: "request_id=RQ-1042; verdict=VERIFIED_FEASIBLE; offered_station_id=station-b",
      proposal: { station_id: "station-b" },
    },
  };
  const message = agentMessageForResponse(result, [verifiedOffer]);
  assert.match(message, /Bạn đã chọn Trạm B/);
  assert.match(message, /không ràng buộc/);
  assert.doesNotMatch(message, /request_id=/);
});

test("Driver-facing numbers use Vietnamese display conventions without changing source values", () => {
  assert.equal(formatDriverMoney("35788.799", "VND"), "35.789 đ");
  assert.equal(formatDriverMoney("27960.000", "VND"), "27.960 đ");
  assert.equal(formatDriverMoney("120000.4", "VND"), "120.000 đ");
  assert.equal(formatDriverMoney("2.000", "TEST_CURRENCY"), "2.000 TEST_CURRENCY");
  assert.equal(formatDriverNumber(1.5, "km"), "1,5 km");
  assert.equal(formatDriverNumber(30, "kW"), "30 kW");
  assert.equal(formatDriverNumber(11.24, "kWh"), "11,2 kWh");
  assert.equal(formatDriverNumber(null, "km"), null);
});

test("Google Maps directions use driver and station coordinates when available", () => {
  const url = googleMapsDirectionsUrl({
    origin: { latitude: 21.01, longitude: 105.8 },
    destination: { latitude: 21.03, longitude: 105.82 },
    destinationLabel: "Trạm thử nghiệm",
  });
  const parsed = new URL(url);
  assert.equal(parsed.origin, "https://www.google.com");
  assert.equal(parsed.searchParams.get("origin"), "21.01,105.8");
  assert.equal(parsed.searchParams.get("destination"), "21.03,105.82");
  assert.equal(parsed.searchParams.get("travelmode"), "driving");
  assert.match(googleMapsDirectionsUrl({ destinationLabel: "Trạm C, Hà Nội" }), /destination=Tr%E1%BA%A1m\+C%2C\+H%C3%A0\+N%E1%BB%99i/);
});

test("Driver explanation translates technical offer terms without changing the offer evidence", () => {
  const displayOffer = {
    ...verifiedOffer,
    economic: { ...verifiedOffer.economic, estimated_procurement_cost: "35788.799", currency: "VND" },
  };
  const result = {
    reply: "station-b is currently VERIFIED_FEASIBLE with 5 minutes travel on charger B-01.",
    offers: [displayOffer],
  };
  const recommendation = agentMessageForResponse(result, [displayOffer]);
  const explanation = agentMessageForResponse(result, [displayOffer], true);
  assert.match(recommendation, /Đã tìm thấy 1 phương án hiện tại/);
  assert.match(explanation, /Trạm B đã được kiểm tra khả năng phục vụ/);
  assert.match(explanation, /35\.789 đ/);
  assert.doesNotMatch(explanation, /35788\.799|Dữ liệu mô phỏng/);
  assert.doesNotMatch(explanation, /VERIFIED_FEASIBLE|PURE_SYNTHETIC|EVIDENCE_ONLY/);
  assert.equal(result.offers[0].status, "VERIFIED_FEASIBLE");
});

import assert from "node:assert/strict";
import test from "node:test";
import {
  attentionItems,
  copilotEvidenceRefs,
  currentOperatorProposal,
  fairnessEvidence,
  networkRows,
  policyComparison,
  requestDetail,
  shouldAttachCopilotResponse,
  timelineEvents,
} from "../lib/operator-view-model.mjs";

const sourceVersion = "minute-615|station-a:1,station-b:1,station-c:2";
const offer = {
  offer_id: `station-b:${sourceVersion}`,
  station_id: "station-b",
  charger_id: "B-01",
  status: "VERIFIED_FEASIBLE",
  source_version: sourceVersion,
};
const request = {
  request_id: "RQ-1042",
  utterance: "I need 20 kWh before 18:00.",
  status: "ACTION_PROPOSAL_READY",
  accepted_station_id: "station-b",
  current_workflow: { stage: "ACTION_PROPOSAL_READY" },
  current_verified_alternatives: [offer],
  workflow_steps: [{ stage: "ACTION_PROPOSAL_READY", status: "current" }],
  proposal: {
    proposal_id: "AP-RQ-1042-2",
    request_id: "RQ-1042",
    station_id: "station-b",
    source_version: sourceVersion,
    non_binding: true,
  },
  authority_summary: { RUNTIME: { available: true }, VERIFIER: { available: true } },
};
const snapshot = {
  notifications: [{
    id: "note-fault",
    severity: "CRITICAL",
    requires_user_action: true,
    type: "CHARGER_FAULT",
    request_id: "RQ-1042",
    source: "SIMULATION",
    canonical_event_id: "evt-fault",
    message: "C-02 faulted.",
  }],
  stations: [{
    id: "station-c",
    name: "Station C",
    health: "FAULT",
    current_minute: 615,
    site_power: { current_load_kw: 32, capacity_kw: 60, source: "RUNTIME_STATE" },
    chargers: [{ id: "C-02", connector: "CCS2", status: "FAULTED", power_kw: 60, session: null }],
    affected_work: [{
      request_id: "RQ-1042",
      charger_id: "C-02",
      phase: "BLOCKED_BY_FAULT",
      service_status: "DISRUPTED",
      remaining_energy_kwh: 18,
      energy_deadline_minute: 1110,
      earliest_start_minute: 614,
    }],
  }],
  requests: [request],
  events: [
    { id: "evt-verified", minute: 615, source: "VERIFIER", type: "VERIFIED_ALTERNATIVE", request_id: "RQ-1042" },
    { id: "evt-disrupted", minute: 615, source: "WORKFLOW", type: "DISRUPTED", request_id: "RQ-1042" },
    { id: "evt-fault", minute: 615, source: "RUNTIME", type: "CHARGER_FAULTED", request_id: "RQ-1042", station_id: "station-c", canonical_event_id: "evt-fault" },
    { id: "evt-other", minute: 614, source: "AGENT", type: "GROUNDED_EXPLANATION", request_id: "RQ-OTHER" },
  ],
};

test("Needs Attention maps real fault identity and deterministic operational priority", () => {
  const items = attentionItems(snapshot);
  assert.equal(items.length, 1);
  assert.equal(items[0].requestId, "RQ-1042");
  assert.equal(items[0].stationId, "station-c");
  assert.equal(items[0].chargerId, "C-02");
  assert.equal(items[0].affectedCount, 1);
  assert.equal(items[0].requiresUserAction, true);
});

test("no notifications produces a truthful empty attention state", () => {
  assert.deepEqual(attentionItems({ ...snapshot, notifications: [] }), []);
});

test("Network Now preserves raw load and capacity without deriving utilization", () => {
  const [station] = networkRows(snapshot);
  assert.deepEqual(station.sitePower, { currentLoadKw: 32, capacityKw: 60, source: "RUNTIME_STATE" });
  assert.equal("utilization" in station.sitePower, false);
  assert.equal(station.chargers[0].status, "FAULTED");
});

test("affected work preserves remaining energy, deadline and service truth", () => {
  const [work] = networkRows(snapshot)[0].affectedWork;
  assert.equal(work.remaining_energy_kwh, 18);
  assert.equal(work.energy_deadline_minute, 1110);
  assert.equal(work.service_status, "DISRUPTED");
  assert.equal("battery_percent" in work, false);
  assert.equal("progress" in work, false);
});

test("timeline correlates only the selected request and preserves authorities", () => {
  const events = timelineEvents(snapshot, "RQ-1042");
  assert.deepEqual(events.map((event) => event.authority), ["RUNTIME", "WORKFLOW", "VERIFIER"]);
  assert.equal(events.some((event) => event.requestId === "RQ-OTHER"), false);
});

test("Copilot evidence refs are sourced from actual events and remain read-only presentation data", () => {
  const refs = copilotEvidenceRefs({ evidence: ["evt-fault", offer.offer_id], mutated_runtime: false }, snapshot, "RQ-1042");
  assert.deepEqual(refs.map((item) => item.authority), ["RUNTIME", "VERIFIER"]);
  assert.equal(refs[0].reference, "evt-fault");
});

test("late Copilot response cannot attach after request context switches", () => {
  const pending = { sequence: 4, requestId: "RQ-1042" };
  assert.equal(shouldAttachCopilotResponse(pending, { sequence: 4, requestId: "RQ-1042" }), true);
  assert.equal(shouldAttachCopilotResponse(pending, { sequence: 5, requestId: "RQ-2048" }), false);
});

test("policy comparison preserves real metrics and fairness provenance without scores", () => {
  const comparison = {
    scenario: "CONGESTION_DEMO",
    provenance: "PURE_SYNTHETIC",
    same_workload: true,
    same_constraints: true,
    same_acceptance_semantics: true,
    same_denominator: 4,
    results: [{
      policy: "P036_OPTIMIZED",
      average_wait_minutes: 12.5,
      unserved_rate: 0.25,
      hard_constraint_violations: 0,
      evidence: { denominator: 4, source: "PURE_SYNTHETIC" },
    }],
  };
  assert.deepEqual(policyComparison(comparison)[0], {
    policy: "P036_OPTIMIZED",
    label: "P-036 Optimized",
    averageWaitMinutes: 12.5,
    unservedRate: 0.25,
    hardConstraintViolations: 0,
    evidence: { denominator: 4, source: "PURE_SYNTHETIC" },
  });
  assert.equal(fairnessEvidence(comparison).provenance, "PURE_SYNTHETIC");
  assert.equal("score" in policyComparison(comparison)[0], false);
});

test("fresh Driver acceptance maps to the same current station, proposal and source for Operator", () => {
  const detail = requestDetail(snapshot, "RQ-1042");
  assert.equal(detail.acceptedStationId, "station-b");
  assert.equal(detail.proposal.station_id, "station-b");
  assert.equal(detail.sourceVersion, sourceVersion);
  assert.equal(currentOperatorProposal(request).proposal_id, "AP-RQ-1042-2");
  assert.equal(currentOperatorProposal({ ...request, accepted_station_id: null }), null);
});

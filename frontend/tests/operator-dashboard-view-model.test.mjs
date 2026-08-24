import assert from "node:assert/strict";
import test from "node:test";

import {
  filterOperatorQueue,
  operatorKpis,
  policyRows,
  sortOperatorQueue,
} from "../lib/operator-dashboard-view-model.mjs";

const requests = [
  { request_id: "ready", utterance: "Có phương án", status: "OPTIONS_AVAILABLE", updated_at: "2026-08-24T01:00:00Z" },
  { request_id: "risk", utterance: "Cần xem lại", status: "SELECTION_REQUIRES_REVIEW", updated_at: "2026-08-24T00:00:00Z" },
  { request_id: "working", utterance: "Đang chạy", status: "OPTIMIZING", updated_at: "2026-08-24T02:00:00Z" },
];

test("operator queue puts requests needing action before processing and ready work", () => {
  assert.deepEqual(sortOperatorQueue(requests).map((item) => item.request_id), ["risk", "working", "ready"]);
  assert.deepEqual(operatorKpis(requests), { total: 3, attention: 1, processing: 1, ready: 1 });
});

test("operator queue filters by business state and Vietnamese text", () => {
  assert.deepEqual(filterOperatorQueue(requests, "READY", "phương án").map((item) => item.request_id), ["ready"]);
  assert.deepEqual(filterOperatorQueue(requests, "ATTENTION", "").map((item) => item.request_id), ["risk"]);
});

test("policy comparison preserves unavailable results instead of inventing metrics", () => {
  const rows = policyRows({
    policy_comparison: [
      { policy_id: "P036", metrics: { comparison_status: "EVALUATED" } },
      { policy_id: "LEAST_LOADED", metrics: { comparison_status: "UNAVAILABLE" } },
    ],
  });
  assert.equal(rows[0].label, "P-036 tối ưu tổng thể");
  assert.equal(rows[0].available, true);
  assert.equal(rows[1].available, false);
});

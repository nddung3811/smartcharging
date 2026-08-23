import assert from "node:assert/strict";
import test from "node:test";

import { formatClockMinute, formatDatedMinute, formatDurationMinutes } from "../lib/time-view-model.mjs";

test("technical minute values render as Vietnamese clock and duration copy", () => {
  assert.equal(formatClockMinute(614), "10:14");
  assert.equal(formatDurationMinutes(614), "10 giờ 14 phút");
  assert.equal(formatDurationMinutes(120), "2 giờ");
  assert.equal(formatDatedMinute(1500, "2026-08-23"), "01:00 · 24/08/2026");
  assert.equal(formatClockMinute(null), null);
});

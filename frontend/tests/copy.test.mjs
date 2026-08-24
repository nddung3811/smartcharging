import assert from "node:assert/strict";
import test from "node:test";

import {
  eventMessage,
  preferenceLabel,
  statusLabel,
  workflowLabel,
  workflowStatusLabel,
} from "../lib/copy.js";

test("primary copy never exposes unknown canonical enums", () => {
  assert.equal(statusLabel("NEW_BACKEND_STATUS"), "Trạng thái chưa được Việt hóa");
  assert.equal(workflowLabel("NEW_WORKFLOW_STAGE"), "Bước xử lý chưa được Việt hóa");
  assert.equal(workflowStatusLabel("new_status"), "Trạng thái bước chưa được Việt hóa");
  assert.equal(preferenceLabel("NEW_PREFERENCE"), "Mức ưu tiên chưa được Việt hóa");
  assert.equal(eventMessage({ type: "NEW_EVENT_TYPE" }), "Đã ghi nhận một thay đổi trong hệ thống.");
});

test("known canonical values retain specific Vietnamese copy", () => {
  assert.equal(statusLabel("OPTIMIZING"), "Đang tối ưu");
  assert.equal(workflowLabel("REVIEW_OPTIONS"), "Xem xét phương án");
  assert.equal(eventMessage({ type: "OPTIMIZATION_COMPLETED" }), "Lần tối ưu đã hoàn tất và kết quả đã được lưu.");
});

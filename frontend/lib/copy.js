export const unavailable = "Không có dữ liệu";

const statusLabels = {
  HEALTHY: "Bình thường",
  FAULT: "Lỗi",
  FAULTED: "Lỗi",
  AVAILABLE: "Sẵn sàng",
  NOT_AVAILABLE: "Không có dữ liệu",
  VERIFIED_FEASIBLE: "Đã xác minh khả thi",
  PROVEN_INFEASIBLE: "Chứng minh không khả thi",
  UNRESOLVED: "Chưa thể kết luận",
  DISRUPTED: "Bị gián đoạn",
  ACTION_PROPOSAL_READY: "Đề xuất hành động đã sẵn sàng",
  RECOVERY_REQUIRED: "Cần xử lý gián đoạn",
  OPTIONS_AVAILABLE: "Có phương án để xem xét",
  REQUESTED: "Đã gửi yêu cầu",
  SUBMITTED: "Đã tiếp nhận",
  OPTIMIZING: "Đang tối ưu",
  REVALIDATING: "Đang xác minh lại",
  SELECTION_REVALIDATED: "Lựa chọn vẫn có thể phục vụ",
  SELECTION_REQUIRES_REVIEW: "Lựa chọn cần được xem lại",
  NO_FEASIBLE_OPTION: "Chưa có phương án khả thi",
  OPTIMIZATION_FAILED: "Chưa thể tính phương án",
  CLARIFICATION_REQUIRED: "Cần làm rõ",
  PASS: "Đạt",
  WAITING: "Đang chờ",
  CHARGING: "Đang sạc",
  COMPLETED: "Đã hoàn tất",
  BLOCKED_BY_FAULT: "Bị chặn do lỗi bộ sạc",
};

const workflowLabels = {
  REVIEW_OPTIONS: "Xem xét phương án",
  REVIEW_REQUIRED: "Xem lại chi tiết yêu cầu",
  EXPLICIT_ACCEPTANCE: "Xác nhận lựa chọn",
  CHECKING_LATEST_STATE: "Kiểm tra trạng thái mới nhất",
  LATEST_STATE_REVALIDATION: "Xác minh lại trạng thái mới nhất",
  VERIFIED_AFTER_REVALIDATION: "Đã xác minh lại",
  ACTION_PROPOSAL_READY: "Đề xuất hành động đã sẵn sàng",
  DISRUPTED: "Bị gián đoạn",
  NEW_VERIFIED_ALTERNATIVE: "Phương án thay thế mới đã được xác minh",
  FRESH_ACCEPTANCE_REQUIRED: "Cần xác nhận lại",
  REVALIDATING: "Đang xác minh lại",
};

const workflowStatusLabels = {
  completed: "Đã hoàn tất",
  current: "Hiện tại",
  next: "Tiếp theo",
  upcoming: "Sắp tới",
};

const authorityDescriptions = {
  RUNTIME: "Trạng thái vật lý / thực thi",
  VERIFIER: "Xác minh tính khả thi",
  WORKFLOW: "Quy trình xử lý",
  AGENT: "Điều phối và giải thích của AI",
};

const eventMessages = {
  REQUEST_SUBMITTED: "Đã gửi yêu cầu sạc.",
  OPTIMIZATION_QUEUED: "Yêu cầu đã được đưa vào hàng chờ tối ưu.",
  LOCATION_UPDATED: "Vị trí và nhu cầu sạc đã được cập nhật.",
  OPTIMIZATION_COMPLETED: "Lần tối ưu đã hoàn tất và kết quả đã được lưu.",
  DRIVER_SELECTION_SUBMITTED: "Tài xế đã gửi lựa chọn phương án.",
  SELECTION_REVALIDATED: "Lựa chọn đã được kiểm tra lại theo trạng thái mới nhất.",
  SELECTION_REQUIRES_REVIEW: "Lựa chọn cần người vận hành xem lại.",
  ROLLING_TICK: "Hệ thống đang kiểm tra lại phương án theo chu kỳ.",
  CHARGER_FAULT: "Đã ghi nhận lỗi bộ sạc.",
  RUNTIME_STATE_CHANGED: "Trạng thái vận hành đã thay đổi.",
  CONVERSATION_TURN_RECORDED: "Trợ lý đã lưu lượt trao đổi với tài xế.",
  OPERATOR_ASSISTANT_TURN_RECORDED: "Trợ lý đã lưu lượt trao đổi với người vận hành.",
  VERIFIED_OPTIONS: "Đã có phương án sạc được xác minh để xem xét.",
  CLARIFICATION_REQUIRED: "Cần bổ sung thông tin trước khi xác minh phương án.",
  EXPLICIT_ACCEPTANCE: "Tài xế đã xác nhận đúng phương án được hiển thị.",
  LATEST_STATE_REVALIDATED: "Phương án đã vượt qua bước xác minh lại theo trạng thái mới nhất.",
  ACTION_PROPOSAL_READY: "Phương án hành động đã sẵn sàng và vẫn là đề xuất không ràng buộc.",
  CHARGER_FAULTED: "Bộ sạc C-02 tại Trạm sạc C đã chuyển sang trạng thái lỗi.",
  DISRUPTED: "Tiến trình sạc bị gián đoạn; hệ thống không thực hiện di chuyển phương tiện.",
  VERIFIED_ALTERNATIVE: "Đã có phương án thay thế mới được xác minh.",
  FRESH_ACCEPTANCE_REQUIRED: "Cần tài xế xác nhận lại trước khi xác minh lại trạng thái.",
  GROUNDED_EXPLANATION: "Trợ lý đã tạo giải thích dựa trên bằng chứng hiện tại.",
  OFFER_EXPIRED: "Phương án cũ đã hết hạn và đang được kiểm tra lại.",
  OPTIMIZATION_FAILED: "Dịch vụ tính phương án chưa phản hồi; yêu cầu vẫn được lưu để thử lại.",
};

export function statusLabel(value) {
  if (!value) return unavailable;
  const canonical = String(value);
  const translated = statusLabels[canonical];
  return translated || "Trạng thái chưa được Việt hóa";
}

export function workflowLabel(stage) {
  if (!stage) return unavailable;
  return workflowLabels[stage] || "Bước xử lý chưa được Việt hóa";
}

export function workflowStatusLabel(status) {
  return workflowStatusLabels[status] || (status ? "Trạng thái bước chưa được Việt hóa" : unavailable);
}

export function preferenceLabel(preference) {
  if (preference === "PREFERRED") return "Được ưu tiên";
  if (preference === "ALTERNATIVE") return "Phương án thay thế";
  if (preference === "ONLY") return "Chỉ trạm này";
  if (preference === "PREFER") return "Ưu tiên";
  if (preference === "ANY") return "Bất kỳ";
  return preference ? "Mức ưu tiên chưa được Việt hóa" : unavailable;
}

export function authorityDescription(source) {
  return authorityDescriptions[source] || unavailable;
}

export function authorityLabel(source) {
  return ({ RUNTIME: "Vận hành", VERIFIER: "Kiểm chứng", WORKFLOW: "Quy trình", AGENT: "Trợ lý", PRODUCT: "Hệ thống", OPTIMIZER: "Bộ tối ưu", DRIVER: "Tài xế", OPERATOR: "Người vận hành", SCHEDULER: "Lịch tự động" })[source]
    || source
    || unavailable;
}

export function requestDescription(value) {
  if (!value) return unavailable;
  if (value === "location-aware recommendation") return "Tìm trạm phù hợp theo vị trí";
  return value;
}

export function runtimePhaseLabel(value) {
  return ({
    WAITING: "Đang chờ",
    CHARGING: "Đang sạc",
    COMPLETED: "Đã hoàn tất",
    BLOCKED_BY_FAULT: "Bị gián đoạn do lỗi bộ sạc",
  })[value] || (value ? "Trạng thái chưa được Việt hóa" : unavailable);
}

export function serviceStatusLabel(value) {
  return ({
    ACTIVE: "Đang phục vụ",
    DISRUPTED: "Bị gián đoạn",
    COMPLETED: "Đã hoàn tất",
    WAITING: "Đang chờ",
  })[value] || (value ? statusLabel(value) : unavailable);
}

export function powerSourceLabel(value) {
  return ({
    REFERENCE_PLAN: "Kế hoạch phân bổ hiện hành",
    RUNTIME_STATE: "Trạng thái bộ sạc hiện tại",
  })[value] || unavailable;
}

export function stationName(stationId) {
  if (!stationId) return unavailable;
  return "Trạm sạc " + String(stationId).replace("station-", "").toUpperCase();
}

export function stationDisplayName(name, stationId) {
  if (stationId) return stationName(stationId);
  if (!name) return unavailable;
  return String(name).replace(/^Station\s+/i, "Trạm sạc ");
}

export function eventMessage(event) {
  if (!event) return unavailable;
  return eventMessages[event.type] || "Đã ghi nhận một thay đổi trong hệ thống.";
}

export function notificationMessage(notification) {
  if (notification?.type === "CHARGER_FAULT") {
    return "Bộ sạc C-02 tại Trạm sạc C bị lỗi; RQ-1042 bị gián đoạn và cần xác nhận lại phương án thay thế.";
  }
  return "Có thông báo vận hành cần người dùng xử lý.";
}

export function workflowSummary(request) {
  return workflowLabel(request?.current_workflow?.stage);
}

export function driverAction(request) {
  const stage = request?.current_workflow?.stage;
  if (stage === "FRESH_ACCEPTANCE_REQUIRED") {
    return {
      label: "Cần xác nhận lại",
      detail: "Chỉ bắt đầu xác minh lại sau khi tài xế xác nhận đúng một phương án thay thế mới.",
    };
  }
  if (stage === "ACTION_PROPOSAL_READY") {
    return {
      label: "Không cần thêm thao tác thực thi",
      detail: "Đây là đề xuất không ràng buộc; không phải đặt chỗ, cam kết phiên sạc hoặc tự động di chuyển phương tiện.",
    };
  }
  if (request?.current_verified_alternatives?.length) {
    return {
      label: "Xem xét và xác nhận một phương án",
      detail: "Việc xác nhận sẽ bắt đầu bước xác minh lại theo trạng thái mới nhất.",
    };
  }
  return {
    label: "Gửi yêu cầu sạc",
    detail: "Hiện chưa có phương án sạc được xác minh.",
  };
}

export function verdictExplanation(verdict, stationId) {
  const subject = stationId ? stationName(stationId) + ": " : "";
  if (verdict === "VERIFIED_FEASIBLE") {
    return subject + "phương án đáp ứng các ràng buộc đã được xác minh. Phương án này không phải là đặt chỗ.";
  }
  if (verdict === "PROVEN_INFEASIBLE") {
    return subject + "các ràng buộc đã nêu được chứng minh là không khả thi trong điều kiện và bằng chứng hiện tại.";
  }
  if (verdict === "UNRESOLVED") {
    return subject + "chưa thể kết luận khả thi hay không khả thi từ bằng chứng hiện tại.";
  }
  return "Chưa có bằng chứng đáng tin cậy cho nội dung này.";
}

export function copilotAnswer(answer) {
  if (!answer) return "Đang tải…";
  if (answer.includes("No current trusted runtime")) {
    return "Chưa có bằng chứng vận hành hoặc quy trình đáng tin cậy cho thấy yêu cầu này đang bị gián đoạn.";
  }
  if (answer.includes("No current verified alternative")) {
    return "Hiện chưa có phương án thay thế đã được xác minh cho yêu cầu này.";
  }
  if (answer.includes("Current verified alternatives are")) {
    const stations = [...answer.matchAll(/station-[a-z0-9-]+/gi)].map((match) => stationName(match[0]));
    return "Các phương án thay thế hiện đã được xác minh: " + stations.join(", ") + ". Cần xác nhận lại; hệ thống chưa thực hiện di chuyển phương tiện.";
  }
  if (answer.includes("entered BLOCKED_BY_FAULT") || answer.includes("workflow is disrupted")) {
    return "Bộ sạc C-02 tại Trạm sạc C đã bị chặn do lỗi. Tiến trình sạc bị gián đoạn; hệ thống không thực hiện di chuyển phương tiện.";
  }
  const count = answer.match(/There are (\d+) current action-required/);
  if (count) return "Hiện có " + count[1] + " thông báo cần xử lý.";
  return "Trợ lý có thể giải thích sự kiện vận hành, kết quả kiểm chứng, trạng thái quy trình và bước tiếp theo an toàn dựa trên bằng chứng hiện tại.";
}

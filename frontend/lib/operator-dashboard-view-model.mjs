const ACTION_STATUSES = new Set([
  "SELECTION_REQUIRES_REVIEW",
  "NO_FEASIBLE_OPTION",
  "OPTIMIZATION_FAILED",
  "NO_SHOW",
  "FAULTED",
]);

const PROCESSING_STATUSES = new Set(["OPTIMIZING", "REVALIDATING", "SELECTION_SUBMITTED", "ACTIVE_CHARGING"]);

export const OPERATOR_STATUS_LABELS = {
  REQUESTED: "Đã tiếp nhận",
  SUBMITTED: "Đã tiếp nhận",
  OPTIMIZING: "Đang tối ưu",
  REVALIDATING: "Đang kiểm tra lại",
  SELECTION_SUBMITTED: "Đã nhận lựa chọn",
  SELECTION_REVALIDATED: "Lựa chọn hợp lệ",
  SELECTION_REQUIRES_REVIEW: "Cần xử lý",
  OPTIONS_AVAILABLE: "Có phương án",
  CLARIFICATION_REQUIRED: "Chờ tài xế bổ sung",
  NO_FEASIBLE_OPTION: "Chưa có phương án",
  OPTIMIZATION_FAILED: "Tối ưu gặp lỗi",
  ACTION_PROPOSAL_READY: "Sẵn sàng thực hiện",
  RESERVED: "Đang giữ chỗ",
  CHECKED_IN: "Đã đến trạm",
  NO_SHOW: "Quá hạn có mặt",
  CANCELLED: "Đã hủy",
  ACTIVE_CHARGING: "Đang sạc",
  COMPLETED: "Đã hoàn tất",
  FAULTED: "Phiên sạc cần xử lý",
};

export const POLICY_LABELS = {
  P036: "P-036 tối ưu tổng thể",
  NEAREST_STATION: "Trạm gần nhất",
  LEAST_LOADED: "Trạm ít tải nhất",
  EARLIEST_COMPLETION: "Hoàn tất sớm nhất",
};

export function operatorStatusLabel(value) {
  return OPERATOR_STATUS_LABELS[value] || "Đang cập nhật";
}

export function requestPriority(request) {
  if (ACTION_STATUSES.has(request.status)) return 0;
  if (PROCESSING_STATUSES.has(request.status)) return 1;
  if (request.status === "OPTIONS_AVAILABLE") return 2;
  if (request.status === "CLARIFICATION_REQUIRED") return 3;
  return 4;
}

export function sortOperatorQueue(requests) {
  return [...requests].sort((left, right) => {
    const priority = requestPriority(left) - requestPriority(right);
    if (priority) return priority;
    return new Date(right.updated_at || 0).getTime() - new Date(left.updated_at || 0).getTime();
  });
}

export function operatorKpis(requests) {
  return {
    total: requests.length,
    attention: requests.filter((request) => ACTION_STATUSES.has(request.status)).length,
    processing: requests.filter((request) => PROCESSING_STATUSES.has(request.status)).length,
    ready: requests.filter((request) => request.status === "OPTIONS_AVAILABLE" || request.status === "ACTION_PROPOSAL_READY").length,
  };
}

export function filterOperatorQueue(requests, filter, query) {
  const normalized = query.trim().toLocaleLowerCase("vi-VN");
  return sortOperatorQueue(requests).filter((request) => {
    const matchesFilter = filter === "ALL"
      || (filter === "ATTENTION" && ACTION_STATUSES.has(request.status))
      || (filter === "PROCESSING" && PROCESSING_STATUSES.has(request.status))
      || (filter === "READY" && ["OPTIONS_AVAILABLE", "ACTION_PROPOSAL_READY"].includes(request.status));
    if (!matchesFilter) return false;
    if (!normalized) return true;
    return `${request.request_id} ${request.utterance}`.toLocaleLowerCase("vi-VN").includes(normalized);
  });
}

export function policyRows(projection) {
  return (projection?.policy_comparison || []).map((row) => ({
    ...row,
    label: POLICY_LABELS[row.policy_id] || row.policy_id,
    available: row.metrics?.comparison_status === "EVALUATED",
  }));
}

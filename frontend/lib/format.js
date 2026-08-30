export function formatDateTime(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: "Asia/Ho_Chi_Minh",
  }).format(new Date(value));
}

export function localDateTimeToIso(value) {
  if (!value) return null;
  // datetime-local has no offset; product inputs are explicitly Vietnam time.
  const normalized = /(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : `${value}:00+07:00`;
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) throw new Error("Thời gian không hợp lệ");
  return parsed.toISOString();
}

export function formatNumber(value, suffix = "") {
  if (value === null || value === undefined) return "—";
  return `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 }).format(value)}${suffix}`;
}

export const STATUS_LABELS = {
  pending: "Đang chờ",
  proposed: "Đề xuất",
  confirmed: "Đã xác nhận",
  scheduled: "Đã lập lịch",
  waiting: "Đang đợi",
  charging: "Đang sạc",
  starting: "Chờ giờ sạc",
  released: "Đã giải phóng",
  active: "Hoạt động",
  busy: "Bận",
  completed: "Hoàn tất",
  charge_finished: "Đã sạc xong · chờ rút",
  unplugged: "Đã rút sạc",
  occupied: "Đang có xe cắm",
  draft: "Bản nháp",
  inactive: "Tạm ngưng",
  maintenance: "Bảo trì",
  cancelled: "Đã hủy",
  infeasible: "Không khả thi",
  approved: "Đã đồng ý",
  rejected: "Đã từ chối",
  expired: "Hết hạn",
  paused: "Tạm dừng",
  stopped: "Đã dừng",
  failed: "Thất bại",
  succeeded: "Thành công",
  running: "Đang xử lý",
  available: "Sẵn sàng",
  offline: "Ngoại tuyến",
  faulted: "Có lỗi",
};

export const OPTIMIZATION_TRIGGER_LABELS = {
  resident_request: "Yêu cầu của tài xế",
  schedule_change: "Lịch sạc thay đổi",
  station_fault: "Trạm hoặc bộ sạc gặp sự cố",
  eta_change: "Thời gian di chuyển thay đổi",
};

export const DECISION_METHOD_LABELS = {
  verified_m3: "Đã kiểm tra tính khả thi",
  verified_engine: "Đã kiểm tra tính khả thi",
};

export function optimizationTriggerLabel(value) {
  return OPTIMIZATION_TRIGGER_LABELS[value] || "Tái đánh giá hệ thống";
}

export function decisionMethodLabel(value) {
  return DECISION_METHOD_LABELS[value] || "Phương án đã xác minh";
}

export function userRoleLabel(value) {
  return {
    resident: "Cư dân",
    operator: "Điều hành viên",
    admin: "Quản trị viên",
  }[value] || "Người dùng";
}

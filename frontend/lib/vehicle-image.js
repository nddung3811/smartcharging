const images = [
  ["vf 8 the all new", "/vehicles/vf8-the-all-new.png"],
  ["vf mpv 7", "/vehicles/vf-mpv-7.png"],
  ["minio green", "/vehicles/minio-green.png"],
  ["herio green", "/vehicles/herio-green.png"],
  ["nerio green", "/vehicles/nerio-green.png"],
  ["limo green", "/vehicles/limo-green.png"],
  ["vf 2", "/vehicles/vf2.png"],
  ["vf 3", "/vehicles/vf3.png"],
  ["vf 5", "/vehicles/vf5.png"],
  ["vf 6", "/vehicles/vf6.png"],
  ["vf 7", "/vehicles/vf7.png"],
  ["vf 8", "/vehicles/vf8.png"],
  ["vf 9", "/vehicles/vf9.png"],
];

export function vehicleImage(modelOrVehicle) {
  const model = modelOrVehicle?.vehicle_model || modelOrVehicle || {};
  const name = String(model.display_name || model.code || "").toLocaleLowerCase("vi");
  return images.find(([key]) => name.includes(key))?.[1] || "/vehicles/vf8.png";
}

export function publicEquipmentName(value, fallback = "Trụ sạc") {
  const raw = String(value || "").trim();
  const dcPower = raw.match(/(?:^|[_-])DC[_-](\d+(?:[.,]\d+)?)(?:[_-]|$)/i);
  if (dcPower) return `Trụ sạc nhanh DC ${dcPower[1].replace(",", ".")} kW`;
  const acPower = raw.match(/(?:^|[_-])AC[_-](\d+(?:[.,]\d+)?)(?:[_-]|$)/i);
  if (acPower) return `Trụ sạc AC ${acPower[1].replace(",", ".")} kW`;
  return raw.replace(/[_-]+/g, " ").replace(/\s*#\s*\d+\b/g, "").trim() || fallback;
}

export function routingSourceLabel(value) {
  const labels = {
    mapbox_driving: "dữ liệu giao thông Mapbox",
    osrm: "dữ liệu đường bộ",
  };
  return labels[String(value || "").toLowerCase()] || "dữ liệu tuyến đường hiện tại";
}

export function verificationLabel(value) {
  const labels = {
    PASS: "Đã kiểm tra và đạt yêu cầu",
    VERIFIED: "Đã kiểm tra và đạt yêu cầu",
    NOT_RUN: "Chưa đủ dữ liệu để kiểm tra",
    FAIL: "Không đạt yêu cầu",
  };
  return labels[String(value || "").toUpperCase()] || "Đã được hệ thống kiểm tra";
}

export function isProposalActive(schedule, now = new Date()) {
  if (schedule?.status !== "proposed") return false;
  const expiresAt = schedule.proposal_expires_at || schedule.created_at;
  if (!expiresAt) return false;
  const derived = schedule.proposal_expires_at
    ? new Date(expiresAt)
    : new Date(new Date(expiresAt).getTime() + 180_000);
  return derived > now;
}

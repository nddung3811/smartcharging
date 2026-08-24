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
  return String(value || fallback).replace(/\s*#\s*\d+\b/g, "").trim() || fallback;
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

export const VISIBLE_SESSION_STATUSES = new Set([
  "starting",
  "charging",
  "paused",
  "charge_finished",
  "stopped",
  "failed",
]);

export function resolveSessionEquipment(session, stations = []) {
  const station = stations.find((item) => item.id === session?.station_id) || null;
  const charger = station?.chargers?.find((item) => item.id === session?.charger_id) || null;
  return {
    station,
    charger,
    stationName: station?.name || "Trạm chưa xác định",
    chargerName: charger?.name || charger?.code || "Trụ chưa xác định",
    chargerPowerKw: charger?.max_power_kw ?? null,
  };
}

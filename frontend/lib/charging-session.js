import { publicEquipmentName } from "./vehicle-image";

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
  const connector = charger?.connectors?.find((item) => item.id === session?.connector_id) || null;
  return {
    station,
    charger,
    connector,
    stationName: station?.name || "Trạm chưa xác định",
    chargerName: publicEquipmentName(charger?.name || charger?.code, "Trụ chưa xác định"),
    chargerPowerKw: connector?.max_power_kw ?? charger?.max_power_kw ?? null,
  };
}

const VEHICLE_TRIGGER_HIDDEN_PATHS = new Set([
  "/dashboard/charging",
  "/dashboard/vehicles",
  "/notifications",
  "/profile",
]);

export function isVehicleTriggerVisible(pathname) {
  return !VEHICLE_TRIGGER_HIDDEN_PATHS.has(pathname);
}

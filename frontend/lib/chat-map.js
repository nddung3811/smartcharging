const CHAT_MAP_PRESENTATIONS = new Set(["recommendations", "station", "directions"]);

export function getChatMapActionLabel(message) {
  if (
    !message?.stationIds?.length
    || !CHAT_MAP_PRESENTATIONS.has(message.mapPresentation)
    || (message.mapPresentation === "recommendations" && message.chargingScheduleId)
  ) {
    return null;
  }

  return "Xem trên bản đồ";
}

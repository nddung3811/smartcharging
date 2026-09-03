export const NO_SHOW_NOTICE_WINDOW_MS = 24 * 60 * 60 * 1000;

export function noShowTimestamp(schedule) {
  return schedule?.released_at || schedule?.updated_at || null;
}

export function isRecentNoShow(schedule, now = Date.now()) {
  if (schedule?.release_reason !== "no_show") return false;
  const timestamp = noShowTimestamp(schedule);
  if (!timestamp) return false;
  const age = now - new Date(timestamp).getTime();
  return Number.isFinite(age) && age >= 0 && age <= NO_SHOW_NOTICE_WINDOW_MS;
}

export function partitionChargingSchedules(schedules = [], sessions = [], now = Date.now()) {
  const liveScheduleIds = new Set(sessions.map((session) => session.schedule_id).filter(Boolean));
  return schedules.reduce((result, schedule) => {
    if (["proposed", "confirmed"].includes(schedule.status)) result.upcoming.push(schedule);
    else if (schedule.status === "active") {
      if (liveScheduleIds.has(schedule.id)) result.activeWithSession.push(schedule);
      else result.activeWithoutSession.push(schedule);
    } else if (isRecentNoShow(schedule, now)) result.noShowNotices.push(schedule);
    return result;
  }, { upcoming: [], activeWithSession: [], activeWithoutSession: [], noShowNotices: [] });
}

export function sessionDurationMinutes(session) {
  const start = session?.started_at || session?.plugged_at;
  const end = session?.ended_at || session?.unplugged_at || session?.charging_completed_at;
  if (!start || !end) return null;
  const minutes = (new Date(end).getTime() - new Date(start).getTime()) / 60_000;
  return Number.isFinite(minutes) && minutes >= 0 ? Math.round(minutes) : null;
}

export function estimatedVehicleRangeKm(vehicle, soc) {
  const capacity = Number(vehicle?.battery_capacity_kwh);
  const consumption = Number(vehicle?.energy_consumption_kwh_per_100_km);
  const currentSoc = Number(soc ?? vehicle?.current_soc);
  if (![capacity, consumption, currentSoc].every(Number.isFinite) || consumption <= 0) return null;
  return Math.max(0, Math.round((capacity * currentSoc) / consumption));
}

import { api } from "@/lib/api/domain";
import { VISIBLE_SESSION_STATUSES } from "@/lib/charging-session";
import { getMockHomeAssistantSuggestion } from "@/lib/mocks/home-dashboard";

const UPCOMING_SCHEDULE_STATUSES = new Set(["proposed", "confirmed", "active"]);

function number(value, fallback = 0) {
  if (value === null || value === undefined || value === "") return fallback;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function connectors(station) {
  return (station?.chargers || []).flatMap((charger) => charger.connectors || []);
}

function summarizeStation(station) {
  const plugs = connectors(station);
  return {
    id: station.id,
    name: station.name,
    address: station.address || "Chưa cập nhật địa chỉ",
    distanceKm: number(station.route_distance_km ?? station.straight_line_distance_km, null),
    durationMinutes: number(station.route_duration_minutes, null),
    availableConnectors: plugs.filter((item) => item.status === "available").length,
    totalConnectors: plugs.length,
    maxPowerKw: Math.max(0, ...plugs.map((item) => number(item.max_power_kw))),
  };
}

function sessionDurationMinutes(session) {
  const start = session.started_at || session.plugged_at;
  const end = session.ended_at || session.unplugged_at || session.charging_completed_at;
  if (!start || !end) return 0;
  return Math.max(0, (new Date(end).getTime() - new Date(start).getTime()) / 60_000);
}

function quickStats(history) {
  return {
    source: "api",
    sessions: history.length,
    energyKwh: history.reduce((sum, item) => sum + number(item.delivered_energy_kwh), 0),
    durationMinutes: history.reduce((sum, item) => sum + sessionDurationMinutes(item), 0),
    totalCost: history.reduce((sum, item) => sum + number(item.actual_cost ?? item.total_amount), 0),
  };
}

function vehicleRangeKm(vehicle, soc) {
  if (soc === null || soc === undefined) return null;
  const battery = number(vehicle?.battery_capacity_kwh ?? vehicle?.vehicle_model?.battery_capacity_kwh);
  const consumption = number(vehicle?.energy_consumption_kwh_per_100_km ?? vehicle?.vehicle_model?.energy_consumption_kwh_per_100_km);
  if (!battery || !consumption) return null;
  return Math.round((battery * Math.max(0, soc) / 100 / consumption) * 100);
}

export function pickDefaultVehicle(vehicles, selectedVehicleId = "") {
  const explicitDefault = vehicles.find((item) => item.isDefault === true || item.is_default === true);
  const currentVehicle = vehicles.find((item) => item.id === selectedVehicleId);
  const vehicle = explicitDefault || currentVehicle || vehicles[0] || null;
  return vehicle ? { ...vehicle, isDefault: true } : null;
}

function pickAssistantSuggestion(agentState, stationById) {
  const offer = agentState?.verifiedOffers?.[0];
  if (!offer) return getMockHomeAssistantSuggestion();
  const station = stationById.get(offer.station_id);
  return {
    source: "verified-cache",
    eyebrow: "Đề xuất đã xác minh",
    title: station?.name || "Bạn có một phương án sạc phù hợp",
    description: offer.route_duration_minutes
      ? `Cách bạn khoảng ${Math.round(number(offer.route_duration_minutes))} phút. Xem lại thông tin trước khi xác nhận.`
      : "Xem lại thời gian, chi phí và điều kiện trước khi xác nhận.",
    actionLabel: "Xem đề xuất",
  };
}

export async function loadHomeDashboard({ latitude = null, longitude = null, selectedVehicleId = "", agentState = null } = {}) {
  const nearbyPromise = latitude != null && longitude != null
    ? api.nearbyStations(latitude, longitude, 10).catch(() => [])
    : Promise.resolve([]);
  const [vehicles, sessions, schedules, requests, history, nearby] = await Promise.all([
    api.vehicles(),
    api.mySessions().catch(() => []),
    api.mySchedules().catch(() => []),
    api.chargingRequests().catch(() => []),
    api.mySessionHistory().catch(() => []),
    nearbyPromise,
  ]);

  const vehicle = pickDefaultVehicle(vehicles, selectedVehicleId);
  const activeSessionItems = sessions.filter((item) => VISIBLE_SESSION_STATUSES.has(item.status));
  const requestIds = new Set(requests.filter((item) => item.vehicle_id === vehicle?.id).map((item) => item.id));
  const nextSchedule = schedules
    .filter((item) => requestIds.has(item.request_id) && UPCOMING_SCHEDULE_STATUSES.has(item.status))
    .sort((left, right) => new Date(left.planned_start_time) - new Date(right.planned_start_time))[0] || null;
  const stationIds = [...new Set([
    ...activeSessionItems.map((item) => item.station_id),
    nextSchedule?.station_id,
    ...(agentState?.verifiedOffers || []).slice(0, 1).map((item) => item.station_id),
  ].filter(Boolean))];
  const stationResults = await Promise.all(stationIds.map((id) => api.station(id).catch(() => null)));
  const stationById = new Map(stationResults.filter(Boolean).map((item) => [item.id, item]));
  const vehicleById = new Map(vehicles.map((item) => [item.id, item]));
  const defaultVehicleSession = activeSessionItems.find((item) => item.vehicle_id === vehicle?.id);
  const socValue = defaultVehicleSession?.current_soc ?? vehicle?.current_soc;
  const soc = socValue === null || socValue === undefined ? null : number(socValue, null);
  const activeSessions = activeSessionItems.map((item) => ({
    ...item,
    station: stationById.get(item.station_id) || null,
    vehicle: vehicleById.get(item.vehicle_id) || null,
  }));

  return {
    source: "api",
    vehicle: vehicle ? {
      ...vehicle,
      soc,
      estimatedRangeKm: vehicleRangeKm(vehicle, soc),
    } : null,
    activeSessions,
    activeSession: activeSessions.find((item) => item.vehicle_id === vehicle?.id) || activeSessions[0] || null,
    nextSchedule: nextSchedule ? {
      ...nextSchedule,
      station: stationById.get(nextSchedule.station_id) || null,
    } : null,
    assistant: pickAssistantSuggestion(agentState, stationById),
    nearbyStations: nearby.slice(0, 3).map(summarizeStation),
    quickStats: quickStats(history),
    hasLocation: latitude != null && longitude != null,
  };
}

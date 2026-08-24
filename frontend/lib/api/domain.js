import { apiRequest } from "./client";

export const api = {
  register: (body) => apiRequest("/auth/register", { method: "POST", body, token: null }),
  me: () => apiRequest("/auth/me"),
  updateMe: (body) => apiRequest("/users/me", { method: "PATCH", body }),
  vehicles: () => apiRequest("/vehicles"),
  vehicleModels: () => apiRequest("/vehicle-models"),
  createVehicle: (body) => apiRequest("/vehicles", { method: "POST", body }),
  updateVehicle: (id, body) => apiRequest(`/vehicles/${id}`, { method: "PATCH", body }),
  requests: () => apiRequest("/charging-requests"),
  request: (id) => apiRequest(`/charging-requests/${id}`),
  createRequest: (body) =>
    apiRequest("/charging-requests", { method: "POST", body }),
  optimizeRequest: (id, idempotencyKey) =>
    apiRequest(`/charging-requests/${id}/optimize`, {
      method: "POST",
      idempotencyKey,
    }),
  recommendVerifiedOffers: (id) =>
    apiRequest(`/verified-decisions/requests/${id}/recommend`, { method: "POST" }),
  verifiedOffers: (id) =>
    apiRequest(`/verified-decisions/requests/${id}/offers`),
  verifiedStrategyComparison: (id) =>
    apiRequest(`/verified-decisions/requests/${id}/strategy-comparison`),
  verifiedOfferExplanation: (id) =>
    apiRequest(`/verified-decisions/offers/${id}/explanation`),
  acceptVerifiedOffer: (id, conversationId = null) =>
    apiRequest(`/verified-decisions/offers/${id}/accept`, {
      method: "POST",
      body: { conversation_id: conversationId },
    }),
  mySchedules: () => apiRequest("/charging-schedules/mine"),
  confirmSchedule: (id, stationId = null) =>
    apiRequest(`/charging-schedules/${id}/confirm`, {
      method: "POST",
      body: { station_id: stationId },
    }),
  cancelRequest: (id) =>
    apiRequest(`/charging-requests/${id}/cancel`, { method: "POST" }),
  conversations: () => apiRequest("/conversations"),
  conversation: (id) => apiRequest(`/conversations/${id}`),
  pendingApprovals: () => apiRequest("/approvals/pending"),
  notifications: () => apiRequest("/notifications"),
  unreadNotificationCount: () => apiRequest("/notifications/unread-count"),
  markNotificationRead: (id) => apiRequest(`/notifications/${id}/read`, { method: "POST" }),
  claimNotificationPopup: (id) => apiRequest(`/notifications/${id}/popup-shown`, { method: "POST" }),
  markAllNotificationsRead: () => apiRequest("/notifications/read-all", { method: "POST" }),
  availableChargers: () => apiRequest("/chargers"),
  chargerTypes: () => apiRequest("/charger-types"),
  stations: (activeOnly = true) => apiRequest(`/stations?active_only=${activeOnly}`),
  nearbyStations: (lat, lon, radius = 20) => apiRequest(`/stations/nearby?latitude=${lat}&longitude=${lon}&radius_km=${radius}`),
  createStation: (body) => apiRequest("/stations", { method: "POST", body, idempotencyKey: body.idempotency_key }),
  updateStation: (id, body) => apiRequest(`/stations/${id}`, { method: "PATCH", body }),
  deleteStation: (id) => apiRequest(`/stations/${id}`, { method: "DELETE" }),
  runFleetOptimization: () => apiRequest("/optimization/run", { method: "POST" }),
  allChargers: () => apiRequest("/chargers/all"),
  updateCharger: (id, body) => apiRequest(`/chargers/${id}`, { method: "PATCH", body }),
  updateChargerStatus: (id, body) => apiRequest(`/chargers/${id}/status`, { method: "PATCH", body }),
  schedules: () => apiRequest("/charging-schedules"),
  activeSessions: () => apiRequest("/charging-sessions/active"),
  mySessions: () => apiRequest("/charging-sessions/mine"),
  mySessionHistory: () => apiRequest("/charging-sessions/mine/history"),
  plugIn: (connectorId, body) => apiRequest(`/charging-sessions/connectors/${connectorId}/plug-in`, { method: "POST", body }),
  unplug: (connectorId, body) => apiRequest(`/charging-sessions/connectors/${connectorId}/unplug`, { method: "POST", body }),
  tickSession: (id, body) => apiRequest(`/charging-sessions/${id}/tick`, { method: "POST", body }),
  sessionSummary: (id) => apiRequest(`/charging-sessions/${id}/summary`),
  finishSession: (id, body) => apiRequest(`/charging-sessions/${id}/finish`, { method: "POST", body }),
  plugScheduledSession: (id) => apiRequest(`/charging-sessions/${id}/plug-in`, { method: "POST" }),
  unplugSession: (id, body) => apiRequest(`/charging-sessions/${id}/unplug`, { method: "POST", body }),
  operatorFinishSession: (id, body) => apiRequest(`/charging-sessions/${id}/operator-finish`, { method: "POST", body }),
  updateSession: (id, body) => apiRequest(`/charging-sessions/${id}`, { method: "PATCH", body }),
  gridTelemetry: () => apiRequest("/telemetry/grid/latest"),
  gridTelemetryHistory: (start, end) => apiRequest(`/telemetry/grid/history?start_time=${encodeURIComponent(start)}&end_time=${encodeURIComponent(end)}`),
  chargerTelemetryHistory: (id, start, end) => apiRequest(`/telemetry/chargers/${id}/history?start_time=${encodeURIComponent(start)}&end_time=${encodeURIComponent(end)}`),
  users: () => apiRequest("/users"),
  createUser: (body) => apiRequest("/users", { method: "POST", body }),
  updateUser: (id, body) => apiRequest(`/users/${id}`, { method: "PATCH", body }),
  auditLogs: (query = "") => apiRequest(`/audit-logs${query ? `?${query}` : ""}`),
};

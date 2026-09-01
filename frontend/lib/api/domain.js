import { apiRequest, normalizeApiError } from "./client";

function queryString(values) {
  const query = new URLSearchParams();
  Object.entries(values || {}).forEach(([key, value]) => {
    if (value !== null && value !== undefined && value !== "") query.set(key, String(value));
  });
  return query.toString();
}

export const api = {
  register: (body) => apiRequest("/auth/register", { method: "POST", body, token: null }),
  me: () => apiRequest("/auth/me"),
  updateMe: (body) => apiRequest("/users/me", { method: "PATCH", body }),
  vehicles: () => apiRequest("/vehicles"),
  vehicleModels: () => apiRequest("/vehicle-models"),
  geocodeAddress: (body) => apiRequest("/geocoding/forward", { method: "POST", body }),
  createVehicle: (body) => apiRequest("/vehicles", { method: "POST", body }),
  updateVehicle: (id, body) => apiRequest(`/vehicles/${id}`, { method: "PATCH", body }),
  chargingRequests: (params = {}) =>
    apiRequest(`/charging-requests?${queryString(params)}`),
  createChargingRequest: (body, idempotencyKey) =>
    apiRequest("/charging-requests", { method: "POST", body, idempotencyKey }),
  recommendChargingRequest: (id) =>
    apiRequest(`/verified-decisions/requests/${id}/recommend`, { method: "POST" }),
  verifiedStrategyComparison: (id) =>
    apiRequest(`/verified-decisions/requests/${id}/strategy-comparison`),
  optimizationRuns: (params = {}) =>
    apiRequest(`/optimization-runs?${queryString(params)}`),
  optimizationRun: (id) => apiRequest(`/optimization-runs/${id}`),
  acceptVerifiedOffer: (id, conversationId = null) =>
    apiRequest(`/verified-decisions/offers/${id}/accept`, {
      method: "POST",
      body: { conversation_id: conversationId },
    }),
  mySchedules: () => apiRequest("/charging-schedules/mine"),
  quoteScheduleHoldExtension: (id, minutes) =>
    apiRequest(`/charging-schedules/${id}/hold-extension/quote`, {
      method: "POST", body: { minutes },
    }),
  extendScheduleHold: (id, body) =>
    apiRequest(`/charging-schedules/${id}/hold-extension`, { method: "POST", body }),
  conversations: () => apiRequest("/conversations"),
  notifications: () => apiRequest("/notifications"),
  markNotificationRead: (id) => apiRequest(`/notifications/${id}/read`, { method: "POST" }),
  claimNotificationPopup: (id) => apiRequest(`/notifications/${id}/popup-shown`, { method: "POST" }),
  markAllNotificationsRead: () => apiRequest("/notifications/read-all", { method: "POST" }),
  chargerTypes: () => apiRequest("/charger-types"),
  stations: (activeOnly = true) => apiRequest(`/stations?active_only=${activeOnly}`),
  station: (id, options = {}) => apiRequest(`/stations/${id}`, options),
  nearbyStations: (lat, lon, radius = 20) => apiRequest(`/stations/nearby?latitude=${lat}&longitude=${lon}&radius_km=${radius}`),
  stationDiscovery: (params, options = {}) =>
    apiRequest(`/station-discovery?${queryString(params)}`, options),
  stationDiscoveryDetail: (id, options = {}) =>
    apiRequest(`/station-discovery/${id}`, options),
  stationDiscoveryRoute: (id, lat, lon, options = {}) =>
    apiRequest(`/station-discovery/${id}/route?latitude=${lat}&longitude=${lon}`, options),
  stationDiscoverySummary: (params = {}, options = {}) =>
    apiRequest(`/station-discovery/summary?${queryString(params)}`, options),
  createStation: (body) => apiRequest("/stations", { method: "POST", body, idempotencyKey: body.idempotency_key }),
  updateStation: (id, body) => apiRequest(`/stations/${id}`, { method: "PATCH", body }),
  deleteStation: (id) => apiRequest(`/stations/${id}`, { method: "DELETE" }),
  allChargers: () => apiRequest("/chargers/all"),
  schedules: () => apiRequest("/charging-schedules"),
  activeSessions: () => apiRequest("/charging-sessions/active"),
  mySessions: () => apiRequest("/charging-sessions/mine"),
  mySessionHistory: () => apiRequest("/charging-sessions/mine/history"),
  sessionSummary: (id) => apiRequest(`/charging-sessions/${id}/summary`),
  plugScheduledSession: (id) => apiRequest(`/charging-sessions/${id}/plug-in`, { method: "POST" }),
  unplugSession: (id, body) => apiRequest(`/charging-sessions/${id}/unplug`, { method: "POST", body }),
  updateSession: (id, body) => apiRequest(`/charging-sessions/${id}`, { method: "PATCH", body }),
  gridTelemetryHistory: (start, end) => apiRequest(`/telemetry/grid/history?start_time=${encodeURIComponent(start)}&end_time=${encodeURIComponent(end)}`),
  chargerTelemetryHistory: (id, start, end) => apiRequest(`/telemetry/chargers/${id}/history?start_time=${encodeURIComponent(start)}&end_time=${encodeURIComponent(end)}`),
  users: () => apiRequest("/users"),
  createUser: (body) => apiRequest("/users", { method: "POST", body }),
  updateUser: (id, body) => apiRequest(`/users/${id}`, { method: "PATCH", body }),
  auditLogs: (query = "") => apiRequest(`/audit-logs${query ? `?${query}` : ""}`),
};

/**
 * Gửi đoạn ghi âm lên server và nhận lại nội dung người dùng vừa nói.
 *
 * Dùng FormData nên apiRequest tự bỏ qua Content-Type để trình duyệt tự đặt
 * kèm boundary — đặt tay sẽ làm hỏng phần multipart.
 */
export async function transcribeSpeech(blob, filename = "speech.webm") {
  const form = new FormData();
  form.append("audio", blob, filename);
  const data = await apiRequest("/chat/transcribe", { method: "POST", body: form });
  return (data?.text || "").trim();
}

export async function createRealtimeTranscriptionCall(sdp) {
  const tokenData = await apiRequest("/chat/transcribe/realtime", { method: "POST" });
  const token = tokenData?.token;
  if (!token) throw new Error("Không nhận được token nhận dạng realtime.");

  const response = await fetch("https://api.openai.com/v1/realtime/calls", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/sdp",
    },
    body: sdp,
  });
  if (!response.ok) {
    const contentType = response.headers.get("content-type") || "";
    const data = contentType.includes("application/json")
      ? await response.json()
      : await response.text();
    throw normalizeApiError(response.status, data);
  }
  return response.text();
}

import { apiRequest } from "./client";

export const api = {
  me: () => apiRequest("/auth/me"),
  vehicles: () => apiRequest("/vehicles"),
  createVehicle: (body) => apiRequest("/vehicles", { method: "POST", body }),
  requests: () => apiRequest("/charging-requests"),
  createRequest: (body) =>
    apiRequest("/charging-requests", { method: "POST", body }),
  optimizeRequest: (id, idempotencyKey) =>
    apiRequest(`/charging-requests/${id}/optimize`, {
      method: "POST",
      idempotencyKey,
    }),
  cancelRequest: (id) =>
    apiRequest(`/charging-requests/${id}/cancel`, { method: "POST" }),
  conversations: () => apiRequest("/conversations"),
  conversation: (id) => apiRequest(`/conversations/${id}`),
  pendingApprovals: () => apiRequest("/approvals/pending"),
  decideApproval: (id, status, responseNote = null) =>
    apiRequest(`/approvals/${id}/decision`, {
      method: "POST",
      body: { status, response_note: responseNote },
    }),
  notifications: () => apiRequest("/notifications"),
  availableChargers: () => apiRequest("/chargers"),
  activeSessions: () => apiRequest("/charging-sessions/active"),
  gridConfig: () => apiRequest("/grid-configs/active"),
  gridTelemetry: () => apiRequest("/telemetry/grid/latest"),
};

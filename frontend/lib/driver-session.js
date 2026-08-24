import { productApi } from "./api";

const SESSION_STORAGE_KEY = "p036.driver-session.v2";

function browserSessionStorage() {
  return typeof window === "undefined" ? null : window.sessionStorage;
}

export async function ensureDriverSession() {
  const storage = browserSessionStorage();
  if (storage) {
    try {
      const existing = JSON.parse(storage.getItem(SESSION_STORAGE_KEY) || "null");
      if (existing?.session_id && existing?.session_token) return existing;
    } catch {
      storage.removeItem(SESSION_STORAGE_KEY);
    }
  }
  if (typeof window !== "undefined") window.location.assign(`/driver/login?next=${encodeURIComponent(window.location.pathname)}`);
  throw new Error("Bạn cần đăng nhập để xem yêu cầu sạc đã lưu.");
}

export function getDriverSession() {
  const storage = browserSessionStorage();
  if (!storage) return null;
  try {
    const current = JSON.parse(storage.getItem(SESSION_STORAGE_KEY) || "null");
    return current?.session_id && current?.session_token ? current : null;
  } catch {
    storage.removeItem(SESSION_STORAGE_KEY);
    return null;
  }
}

export function setDriverSession(session) {
  if (!session?.session_id || !session?.session_token) throw new Error("Phiên đăng nhập không hợp lệ.");
  browserSessionStorage()?.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
}

export function clearDriverSession() {
  browserSessionStorage()?.removeItem(SESSION_STORAGE_KEY);
}

export async function driverSessionApi(path, options = {}) {
  const session = await ensureDriverSession();
  return productApi(path, {
    ...options,
    headers: {
      Authorization: `Bearer ${session.session_token}`,
      "X-Driver-Session": session.session_id,
      ...(options.headers || {}),
    },
  });
}

export function newIdempotencyKey(prefix = "request") {
  const id = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${prefix}-${id}`;
}

export async function createDurableDriverRequest(utterance, { deferOptimization = false } = {}) {
  return driverSessionApi("/api/product/v2/driver/requests", {
    method: "POST",
    headers: { "Idempotency-Key": newIdempotencyKey("create") },
    body: JSON.stringify({ utterance, defer_optimization: deferOptimization }),
  });
}

export async function listDurableDriverRequests() {
  const payload = await driverSessionApi("/api/product/v2/driver/requests");
  return Array.isArray(payload?.requests) ? payload.requests : [];
}

export async function setDurableDriverLocation(requestId, expectedVersion, values) {
  return driverSessionApi(`/api/product/v2/driver/requests/${requestId}/location`, {
    method: "POST",
    headers: { "Idempotency-Key": newIdempotencyKey("location") },
    body: JSON.stringify({ ...values, expected_version: expectedVersion }),
  });
}

export async function waitForDurableOptimization(requestId, { timeoutMs = 5_000, intervalMs = 500 } = {}) {
  const startedAt = Date.now();
  let current = await driverSessionApi(`/api/product/v2/driver/requests/${requestId}`);
  while (["SUBMITTED", "OPTIMIZING", "REVALIDATING"].includes(current?.status)) {
    if (Date.now() - startedAt >= timeoutMs) return current;
    await new Promise((resolve) => globalThis.setTimeout(resolve, intervalMs));
    current = await driverSessionApi(`/api/product/v2/driver/requests/${requestId}`);
  }
  return current;
}

export async function explainDurableOffer(requestId, stationId) {
  return driverSessionApi(`/api/product/v2/driver/requests/${requestId}/explanations`, {
    method: "POST",
    body: JSON.stringify({ station_id: stationId }),
  });
}

export async function continueDurableConversation(requestId, utterance) {
  return driverSessionApi(`/api/product/v2/driver/requests/${requestId}/conversation`, {
    method: "POST",
    body: JSON.stringify({ utterance }),
  });
}

export async function resetDurableDriverDemo() {
  return driverSessionApi("/api/product/v2/driver/demo/reset", {
    method: "POST",
    body: JSON.stringify({ confirmation: "RESET_MY_DEMO" }),
  });
}

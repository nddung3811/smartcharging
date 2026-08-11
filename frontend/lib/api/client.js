import { API_BASE_URL } from "./config";
import { clearAccessToken, getAccessToken } from "../auth/storage";

export class ApiError extends Error {
  constructor(message, status, code = null, details = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export async function apiRequest(path, options = {}) {
  const token = options.token ?? getAccessToken();
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (options.idempotencyKey) {
    headers.set("Idempotency-Key", options.idempotencyKey);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    body:
      options.body && !(options.body instanceof FormData)
        ? JSON.stringify(options.body)
        : options.body,
  });

  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    if (response.status === 401) clearAccessToken();
    throw normalizeApiError(response.status, data);
  }
  return data;
}

export function normalizeApiError(status, data) {
  const fallback = "Không thể hoàn tất yêu cầu. Vui lòng thử lại.";
  if (!data || typeof data !== "object") {
    return new ApiError(typeof data === "string" && data ? data : fallback, status);
  }
  const detail = data.detail;
  let message = fallback;
  if (typeof detail === "string") message = detail;
  if (Array.isArray(detail)) {
    message = detail.map((item) => item.msg || "Dữ liệu không hợp lệ").join("; ");
  }
  return new ApiError(message, status, data.code || null, detail);
}

export async function login(email, password) {
  const form = new URLSearchParams({ username: email, password });
  const response = await fetch(`${API_BASE_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form,
  });
  const data = await response.json();
  if (!response.ok) throw normalizeApiError(response.status, data);
  return data;
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const OPERATOR_TOKEN_KEY = "p036_operator_token";
const REQUEST_TIMEOUT_MESSAGE = "Yêu cầu tới dịch vụ P-036 mất quá lâu. Hãy thử lại.";

export function setOperatorToken(token) {
  if (typeof window !== "undefined") window.sessionStorage.setItem(OPERATOR_TOKEN_KEY, token);
}

export function clearOperatorToken() {
  if (typeof window !== "undefined") window.sessionStorage.removeItem(OPERATOR_TOKEN_KEY);
}

export function getOperatorToken() {
  return typeof window === "undefined" ? "" : window.sessionStorage.getItem(OPERATOR_TOKEN_KEY) || "";
}

function responseErrorMessage(status) {
  if (status === 404) return "Không tìm thấy dữ liệu được yêu cầu.";
  if (status === 409) return "Dữ liệu vừa thay đổi. Hãy làm mới rồi thử lại.";
  if (status === 422) return "Thông tin gửi lên chưa hợp lệ. Hãy kiểm tra lại các trường đã nhập.";
  if (status >= 500) return "Dịch vụ P-036 đang tạm thời gián đoạn. Hãy thử lại sau.";
  return "Không thể hoàn tất thao tác lúc này.";
}

export async function productApi(path, options = {}) {
  const { timeoutMs, ...fetchOptions } = options;
  const controller = new AbortController();
  const hasTimeout = Number.isFinite(timeoutMs) && timeoutMs > 0;
  const timeoutId = hasTimeout ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    const operatorRequest = path.includes("/operator/") && !path.endsWith("/operator/session");
    const operatorToken = operatorRequest ? getOperatorToken() : "";
    const response = await fetch(`${API_BASE}${path}`, {
      ...fetchOptions,
      headers: {
        "Content-Type": "application/json",
        ...(operatorToken ? { Authorization: `Bearer ${operatorToken}` } : {}),
        ...(fetchOptions.headers || {}),
      },
      cache: "no-store",
      signal: controller.signal,
    });
    if (!response.ok) {
      if (response.status === 401 && operatorRequest) {
        clearOperatorToken();
        if (typeof window !== "undefined") window.location.assign(`/operator/login?next=${encodeURIComponent(window.location.pathname)}`);
        throw new Error("Phiên đăng nhập vận hành đã hết hạn.");
      }
      throw new Error(responseErrorMessage(response.status));
    }
    return response.json();
  } catch (error) {
    if (controller.signal.aborted) throw new Error(REQUEST_TIMEOUT_MESSAGE);
    if (error instanceof Error && [
      "Không tìm thấy dữ liệu được yêu cầu.",
      "Dữ liệu vừa thay đổi. Hãy làm mới rồi thử lại.",
      "Thông tin gửi lên chưa hợp lệ. Hãy kiểm tra lại các trường đã nhập.",
      "Dịch vụ P-036 đang tạm thời gián đoạn. Hãy thử lại sau.",
      "Không thể hoàn tất thao tác lúc này.",
      "Phiên đăng nhập vận hành đã hết hạn.",
    ].includes(error.message)) throw error;
    throw new Error("Không thể kết nối tới dịch vụ P-036.");
  } finally {
    if (timeoutId !== null) clearTimeout(timeoutId);
  }
}

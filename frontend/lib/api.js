const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export async function productApi(path, options = {}) {
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      cache: "no-store",
    });
    if (!response.ok) {
      let detail = "";
      try {
        const payload = await response.json();
        detail = typeof payload?.detail === "string" ? payload.detail : "";
      } catch {
        // An invalid error body is still a transport/API failure, never Product truth.
      }
      throw new Error(`Không thể hoàn tất yêu cầu Product${detail ? `: ${detail}` : ` (HTTP ${response.status})`}.`);
    }
    return response.json();
  } catch (error) {
    if (error instanceof Error && error.message.startsWith("Không thể hoàn tất yêu cầu Product")) throw error;
    throw new Error("Không thể kết nối tới dịch vụ P-036.");
  }
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
export async function productApi(path, options = {}) {
  try {
    const response = await fetch(`${API_BASE}${path}`, { ...options, headers: { "Content-Type": "application/json", ...(options.headers || {}) }, cache: "no-store" });
    if (!response.ok) throw new Error("Không thể kết nối tới máy chủ (HTTP " + response.status + ").");
    return response.json();
  } catch (error) {
    if (error instanceof Error && error.message.startsWith("Không thể kết nối")) throw error;
    throw new Error("Không thể kết nối tới máy chủ.");
  }
}

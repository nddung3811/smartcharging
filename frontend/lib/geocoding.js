import { api } from "@/lib/api/domain";

export async function geocodeAddress(query, proximity = null) {
  const normalized = String(query || "").trim().replace(/\s+/g, " ");
  if (normalized.length < 3) throw new Error("Hãy nhập địa chỉ hoặc khu vực rõ hơn.");
  const response = await api.geocodeAddress({
    query: normalized,
    ...(proximity?.latitude != null && proximity?.longitude != null
      ? {
        proximity_latitude: proximity.latitude,
        proximity_longitude: proximity.longitude,
      }
      : {}),
  });
  return response.result;
}

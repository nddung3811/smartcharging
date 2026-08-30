export async function geocodeAddress(query, token, fetchImpl = fetch) {
  const normalized = String(query || "").trim().replace(/\s+/g, " ");
  if (normalized.length < 3) throw new Error("Hãy nhập địa chỉ hoặc khu vực rõ hơn.");
  if (!token) throw new Error("Dịch vụ tìm địa chỉ chưa được cấu hình.");

  const params = new URLSearchParams({
    q: normalized,
    country: "vn",
    language: "vi",
    limit: "5",
    access_token: token,
  });
  const response = await fetchImpl(
    `https://api.mapbox.com/search/geocode/v6/forward?${params}`,
  );
  if (!response.ok) throw new Error("Không thể tìm địa chỉ lúc này.");
  const features = (await response.json()).features || [];
  const feature = features[0];
  const coordinates = feature?.geometry?.coordinates;
  if (!Array.isArray(coordinates) || coordinates.length < 2) {
    throw new Error("Không tìm thấy địa điểm phù hợp. Hãy thử mô tả khác.");
  }
  const properties = feature.properties || {};
  return {
    latitude: Number(coordinates[1]),
    longitude: Number(coordinates[0]),
    label: properties.full_address
      || feature.place_name
      || properties.name
      || normalized,
    source: "mapbox_geocoding",
  };
}

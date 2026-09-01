const AMENITY_SETS = [
  ["wifi", "restroom"],
  ["restroom", "coffee"],
  ["wifi", "shopping"],
  ["coffee"],
];

function stableHash(value) {
  return [...String(value || "station")].reduce(
    (hash, character) => ((hash * 31) + character.charCodeAt(0)) >>> 0,
    7,
  );
}

// TODO backend: replace these presentation-only fields when rating and amenities
// are included in the station API. Operational station facts are never mocked here.
export function mockMobileStationPresentation(station) {
  const hash = stableHash(station.id);
  return {
    ...(station.rating == null ? { rating: Number((4.3 + (hash % 6) / 10).toFixed(1)) } : {}),
    ...(!Array.isArray(station.amenities) ? { amenities: AMENITY_SETS[hash % AMENITY_SETS.length] } : {}),
  };
}

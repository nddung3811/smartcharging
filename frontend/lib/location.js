import { validCoordinate } from "@/lib/map";

const MAX_USABLE_ACCURACY_M = 1_000;
const STALE_LOCATION_MS = 10 * 60 * 1_000;

function distanceKm(left, right) {
  const toRadians = (value) => (value * Math.PI) / 180;
  const lat1 = toRadians(left.latitude);
  const lat2 = toRadians(right.latitude);
  const deltaLat = lat2 - lat1;
  const deltaLon = toRadians(right.longitude - left.longitude);
  const value = Math.sin(deltaLat / 2) ** 2
    + Math.cos(lat1) * Math.cos(lat2) * Math.sin(deltaLon / 2) ** 2;
  return 6371 * 2 * Math.atan2(Math.sqrt(value), Math.sqrt(1 - value));
}

export function locationFromPosition({ coords, timestamp }) {
  return {
    latitude: coords.latitude,
    longitude: coords.longitude,
    accuracy_m: Number.isFinite(coords.accuracy) ? coords.accuracy : null,
    observed_at: new Date(timestamp || Date.now()).toISOString(),
  };
}

export function preferLocation(current, candidate) {
  if (!validCoordinate(candidate?.latitude, candidate?.longitude)) return current || null;
  const candidateAccuracy = Number(candidate.accuracy_m);
  if (Number.isFinite(candidateAccuracy) && candidateAccuracy > MAX_USABLE_ACCURACY_M) {
    return current || null;
  }
  if (!current || !validCoordinate(current.latitude, current.longitude)) return candidate;

  const currentTime = Date.parse(current.observed_at || "");
  if (!Number.isFinite(currentTime) || Date.now() - currentTime > STALE_LOCATION_MS) return candidate;

  const movementKm = distanceKm(current, candidate);
  const currentAccuracy = Number(current.accuracy_m);
  const uncertaintyKm = Math.max(
    0.25,
    ((Number.isFinite(candidateAccuracy) ? candidateAccuracy : 0)
      + (Number.isFinite(currentAccuracy) ? currentAccuracy : 0)) / 1000,
  );
  if (movementKm > uncertaintyKm * 2 && candidateAccuracy > 100) return current;
  return candidate;
}

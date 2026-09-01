const BUSY_CONNECTOR_STATUSES = new Set(["charging", "occupied", "reserved", "busy"]);
const DC_CONNECTOR_TYPES = new Set(["ccs2", "chademo", "gbt_dc", "dc"]);
const AC_CONNECTOR_TYPES = new Set(["type_1", "type_2", "gbt_ac", "ac"]);

function finiteNumber(value, fallback = null) {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

function stationConnectors(station) {
  return (station?.chargers || []).flatMap((charger) => charger.connectors || []);
}

function connectorTypes(station, connectors) {
  return [...new Set([
    ...(station?.capability_connector_types || []),
    ...connectors.map((connector) => connector.connector_type),
  ].filter(Boolean).map((type) => String(type).toLowerCase()))];
}

export function mobileStationStatus(station) {
  const connectors = stationConnectors(station);
  if (connectors.some((connector) => connector.status === "available")) return "AVAILABLE";
  if (connectors.some((connector) => BUSY_CONNECTOR_STATUSES.has(String(connector.status).toLowerCase()))) return "BUSY";
  if (connectors.length > 0) return "FULL";
  if (["inactive", "offline", "unavailable", "faulted"].includes(String(station?.status || station?.source_status).toLowerCase())) return "FULL";
  return "UNKNOWN";
}

export function toMobileStation(station) {
  const connectors = stationConnectors(station);
  const types = connectorTypes(station, connectors);
  const powers = [
    station?.raw_max_power_kw,
    ...connectors.map((connector) => connector.max_power_kw),
    ...(station?.chargers || []).map((charger) => charger.max_power_kw),
  ].map((value) => finiteNumber(value, 0));
  const availablePorts = connectors.filter((connector) => connector.status === "available").length;
  const rawTotal = finiteNumber(station?.raw_connector_count, null);
  const totalPorts = connectors.length || rawTotal;
  const hasDc = types.some((type) => DC_CONNECTOR_TYPES.has(type));
  const hasAc = types.some((type) => AC_CONNECTOR_TYPES.has(type));

  return {
    ...station,
    distanceKm: finiteNumber(station?.route_distance_km ?? station?.straight_line_distance_km, null),
    travelMinutes: finiteNumber(station?.route_duration_minutes ?? station?.travel_minutes, null),
    chargerType: hasDc ? "DC" : hasAc ? "AC" : null,
    connectorKinds: [...(hasDc ? ["DC"] : []), ...(hasAc ? ["AC"] : [])],
    maxPowerKw: Math.max(0, ...powers),
    availablePorts: connectors.length > 0 ? availablePorts : null,
    totalPorts,
    mobileStatus: mobileStationStatus(station),
  };
}

export function filterMobileStations(stations, { query = "", filter = "all", requiredIds = [] } = {}) {
  const normalizedQuery = String(query).trim().toLocaleLowerCase("vi");
  const required = new Set(requiredIds.map(String));
  return stations.filter((station) => {
    if (required.has(String(station.id))) return true;
    const matchesQuery = !normalizedQuery || [station.name, station.address]
      .filter(Boolean)
      .some((value) => String(value).toLocaleLowerCase("vi").includes(normalizedQuery));
    if (!matchesQuery) return false;
    if (filter === "dc") return station.connectorKinds.includes("DC");
    if (filter === "ac") return station.connectorKinds.includes("AC");
    if (filter === "available") return station.mobileStatus === "AVAILABLE";
    return true;
  });
}

export function includeRequiredStations(stations, requiredStations) {
  const merged = new Map();
  [...(stations || []), ...(requiredStations || [])].forEach((station) => {
    if (!station?.id) return;
    const id = String(station.id);
    merged.set(id, { ...(merged.get(id) || {}), ...station });
  });
  return [...merged.values()];
}

export function summarizeMobileStations(stations) {
  return stations.reduce((summary, station) => {
    if (station.mobileStatus === "AVAILABLE") summary.available += 1;
    else if (station.mobileStatus === "BUSY") summary.busy += 1;
    else if (station.mobileStatus === "FULL") summary.full += 1;
    return summary;
  }, { total: stations.length, available: 0, busy: 0, full: 0 });
}

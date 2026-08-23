const severityRank = {
  CRITICAL: 5,
  HIGH: 4,
  WARNING: 3,
  MEDIUM: 2,
  INFO: 1,
};

const policyLabels = {
  NEAREST_STATION: "Trạm gần nhất",
  LEAST_LOADED: "Trạm ít tải nhất",
  EARLIEST_COMPLETION: "Hoàn tất sớm nhất",
  P036_OPTIMIZED: "P-036 tối ưu",
};

const eventLabels = {
  REQUEST_SUBMITTED: "Đã gửi yêu cầu",
  VERIFIED_OPTIONS: "Đã kiểm tra phương án",
  CHARGER_FAULTED: "Bộ sạc gặp lỗi",
  DISRUPTED: "Phiên sạc bị gián đoạn",
  VERIFIED_ALTERNATIVE: "Đã kiểm tra phương án thay thế",
  FRESH_ACCEPTANCE_REQUIRED: "Cần tài xế xác nhận lại",
};

const attentionLabels = {
  CHARGER_FAULT: "Lỗi bộ sạc",
  CHARGER_RECOVERY: "Bộ sạc đã phục hồi",
  VERIFIED_ALTERNATIVE: "Có phương án thay thế đã xác minh",
  NO_VERIFIED_ALTERNATIVE: "Chưa có phương án thay thế đủ bằng chứng",
};

function valueOrNull(value) {
  return value === null || value === undefined ? null : value;
}

export function attentionItems(snapshot) {
  const events = snapshot?.events || [];
  const stations = snapshot?.stations || [];
  return (snapshot?.notifications || []).map((notification) => {
    const event = events.find((item) => (
      item.canonical_event_id === notification.canonical_event_id
      && (item.source === "RUNTIME" || item.request_id === notification.request_id)
    ));
    const station = stations.find((item) => item.id === event?.station_id)
      || stations.find((item) => item.affected_work?.some((work) => work.request_id === notification.request_id));
    const affected = (station?.affected_work || []).filter(
      (work) => !notification.request_id || work.request_id === notification.request_id,
    );
    const charger = station?.chargers?.find((item) => item.status === "FAULTED")
      || station?.chargers?.find((item) => affected.some((work) => work.charger_id === item.id));
    return {
      id: notification.id,
      type: notification.type,
      label: attentionLabels[notification.type] || notification.type,
      severity: notification.severity,
      requiresUserAction: notification.requires_user_action === true,
      requestId: valueOrNull(notification.request_id),
      stationId: valueOrNull(station?.id || event?.station_id),
      chargerId: valueOrNull(charger?.id || affected[0]?.charger_id),
      minute: valueOrNull(event?.minute ?? station?.current_minute),
      affectedCount: affected.length,
      message: notification.message,
      source: notification.source,
      canonicalEventId: notification.canonical_event_id,
    };
  }).sort((left, right) => (
    Number(right.requiresUserAction) - Number(left.requiresUserAction)
    || (severityRank[right.severity] || 0) - (severityRank[left.severity] || 0)
    || (right.minute ?? -1) - (left.minute ?? -1)
    || left.id.localeCompare(right.id)
  ));
}

export function networkRows(snapshot) {
  return (snapshot?.stations || []).map((station) => ({
    id: station.id,
    name: station.name,
    health: station.health,
    currentMinute: valueOrNull(station.current_minute),
    sitePower: station.site_power ? {
      currentLoadKw: valueOrNull(station.site_power.current_load_kw),
      capacityKw: valueOrNull(station.site_power.capacity_kw),
      source: valueOrNull(station.site_power.source),
    } : null,
    chargers: (station.chargers || []).map((charger) => ({
      id: charger.id,
      connector: valueOrNull(charger.connector),
      status: charger.status,
      powerKw: valueOrNull(charger.power_kw),
      session: charger.session || null,
    })),
    affectedWork: (station.affected_work || []).map((work) => ({ ...work, station_id: station.id })),
  }));
}

export function currentNetworkMinute(snapshot) {
  const minutes = (snapshot?.stations || [])
    .map((station) => station.current_minute)
    .filter((minute) => Number.isFinite(minute));
  return minutes.length ? Math.max(...minutes) : null;
}

export function currentOperatorProposal(request) {
  const proposal = request?.proposal;
  const offers = request?.current_verified_alternatives || [];
  if (!proposal) return null;
  const offer = offers.find((item) => (
    item.station_id === request.accepted_station_id
    && item.station_id === proposal.station_id
    && item.source_version === proposal.source_version
  ));
  const current = (
    request.current_workflow?.stage === "ACTION_PROPOSAL_READY"
    && proposal.request_id === request.request_id
    && proposal.non_binding === true
    && Boolean(offer)
  );
  return current ? { ...proposal, offer } : null;
}

export function requestDetail(snapshot, requestId) {
  const request = (snapshot?.requests || []).find((item) => item.request_id === requestId) || null;
  if (!request) return null;
  const affectedWork = (snapshot?.stations || []).flatMap((station) => (
    (station.affected_work || [])
      .filter((work) => work.request_id === requestId)
      .map((work) => ({ ...work, station_id: station.id, current_minute: station.current_minute }))
  ));
  const offers = request.current_verified_alternatives || [];
  const proposal = currentOperatorProposal(request);
  const acceptedOffer = offers.find((offer) => offer.station_id === request.accepted_station_id) || null;
  return {
    request,
    requestId: request.request_id,
    utterance: request.utterance,
    status: request.status,
    workflow: request.current_workflow || null,
    workflowSteps: request.workflow_steps || [],
    acceptedStationId: valueOrNull(request.accepted_station_id),
    proposal,
    proposalIsCurrent: Boolean(proposal),
    alternatives: offers,
    acceptedOffer,
    operationalState: request.current_operational_state || null,
    affectedWork,
    authoritySummary: request.authority_summary || {},
    sourceVersion: proposal?.source_version || acceptedOffer?.source_version || offers[0]?.source_version || null,
  };
}

export function timelineEvents(snapshot, requestId) {
  return (snapshot?.events || [])
    .map((event, index) => ({ event, index }))
    .filter(({ event }) => !requestId || event.request_id === requestId)
    .sort((left, right) => (
      (left.event.minute ?? -1) - (right.event.minute ?? -1)
      || right.index - left.index
      || String(left.event.id).localeCompare(String(right.event.id))
    ))
    .map(({ event }) => ({
      id: event.id,
      minute: valueOrNull(event.minute),
      authority: event.source,
      type: event.type,
      requestId: valueOrNull(event.request_id),
      stationId: valueOrNull(event.station_id),
      message: event.message,
      canonicalEventId: valueOrNull(event.canonical_event_id),
      evidence: event.evidence || [],
    }));
}

export function copilotEvidenceRefs(response, snapshot, requestId) {
  const detail = requestDetail(snapshot, requestId);
  return (response?.evidence || []).map((reference) => {
    const event = (snapshot?.events || []).find((item) => item.id === reference);
    const offer = detail?.alternatives.find((item) => item.offer_id === reference);
    const notification = (snapshot?.notifications || []).find((item) => item.id === reference);
    return {
      reference,
      authority: event?.source || (offer ? "VERIFIER" : notification ? "RUNTIME" : "EVIDENCE"),
      label: eventLabels[event?.type] || (offer ? offer.station_id : eventLabels[notification?.type] || reference),
    };
  });
}

export function policyComparison(comparison) {
  return (comparison?.results || []).map((result) => ({
    policy: result.policy,
    label: policyLabels[result.policy] || result.policy,
    averageWaitMinutes: valueOrNull(result.average_wait_minutes),
    unservedRate: valueOrNull(result.unserved_rate),
    hardConstraintViolations: valueOrNull(result.hard_constraint_violations),
    evidence: result.evidence || null,
  }));
}

export function fairnessEvidence(comparison) {
  if (!comparison) return null;
  return {
    sameWorkload: comparison.same_workload === true,
    sameConstraints: comparison.same_constraints === true,
    sameAcceptanceSemantics: comparison.same_acceptance_semantics === true,
    sameDenominator: valueOrNull(comparison.same_denominator),
    provenance: valueOrNull(comparison.provenance),
    scenario: valueOrNull(comparison.scenario),
  };
}

export function operatorSuggestions(detail, attentionCount = 0) {
  if (!detail) return [];
  const suggestions = [];
  if (detail.affectedWork.length || detail.operationalState?.service_status === "DISRUPTED") {
    suggestions.push("Tại sao yêu cầu này bị gián đoạn?", "Điều gì vừa thay đổi?");
  }
  if (detail.alternatives.length) {
    suggestions.push("Có phương án thay thế nào đã được xác minh?");
  }
  if (detail.status === "UNRESOLVED" || detail.status === "NO_VERIFIED_ALTERNATIVE") {
    suggestions.push("Tại sao yêu cầu này chưa đủ bằng chứng?");
  }
  if (attentionCount) suggestions.push("Có bao nhiêu mục cần chú ý?");
  return [...new Set(suggestions)].slice(0, 4);
}

export function shouldAttachCopilotResponse(operation, activeContext) {
  return Boolean(
    operation
    && activeContext
    && operation.sequence === activeContext.sequence
    && operation.requestId === activeContext.requestId
  );
}

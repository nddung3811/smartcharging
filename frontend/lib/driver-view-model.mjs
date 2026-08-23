export const DRIVER_REQUEST_ID = "RQ-1042";

const OFFER_STATUS = {
  VERIFIED_FEASIBLE: {
    label: "Khả thi — đã xác minh",
    tone: "verified",
    description: "Phương án có bằng chứng xác minh khả thi trong trạng thái nguồn hiện hành.",
  },
  PROVEN_INFEASIBLE: {
    label: "Đã chứng minh không khả thi",
    tone: "infeasible",
    description: "Phương án đã được chứng minh không đáp ứng ràng buộc trong bằng chứng hiện hành.",
  },
  UNRESOLVED: {
    label: "Chưa đủ bằng chứng",
    tone: "unresolved",
    description: "Chưa đủ bằng chứng không có nghĩa là phương án đã được chứng minh không khả thi.",
  },
};

const REQUEST_STATUS = {
  OPTIONS_AVAILABLE: "Có phương án để xem xét",
  CLARIFICATION_REQUIRED: "Cần thêm thông tin",
  SAFE_FAILURE: "Chưa có phương án đủ bằng chứng",
  STATE_CHANGED: "Bằng chứng trước đã hết hiệu lực",
  ACTION_PROPOSAL_READY: "ActionProposal hiện hành",
  RECOVERY_REQUIRED: "Cần xem xét phương án thay thế",
  NO_VERIFIED_ALTERNATIVE: "Chưa có phương án thay thế đủ bằng chứng",
};

export function hasValue(value) {
  return value !== null && value !== undefined && value !== "";
}

export function formatMinute(minute) {
  if (!Number.isFinite(minute)) return null;
  return `${Math.floor(minute / 60)}:${String(minute % 60).padStart(2, "0")}`;
}

export function formatTravel(minutes) {
  return Number.isFinite(minutes) ? `${minutes} phút` : null;
}

export function stationName(stationId) {
  if (!stationId) return "Trạm chưa xác định";
  return `Trạm ${String(stationId).replace("station-", "").toUpperCase()}`;
}

export function offerStatusMeta(status) {
  return OFFER_STATUS[status] || {
    label: status ? String(status).replaceAll("_", " ") : "Chưa có trạng thái",
    tone: "neutral",
    description: "Backend chưa cung cấp diễn giải bổ sung cho trạng thái này.",
  };
}

export function requestStatusLabel(status) {
  return REQUEST_STATUS[status] || (status ? String(status).replaceAll("_", " ") : "Chưa có yêu cầu");
}

export function isOfferSelectable(offer) {
  return offer?.status === "VERIFIED_FEASIBLE";
}

export function economicEvidence(offer) {
  const economic = offer?.economic;
  if (
    economic?.availability !== "EVALUATED" ||
    !hasValue(economic.estimated_procurement_cost) ||
    !hasValue(economic.currency)
  ) {
    return null;
  }
  return {
    cost: String(economic.estimated_procurement_cost),
    currency: String(economic.currency),
    rank: hasValue(economic.economic_rank) ? economic.economic_rank : null,
    rankingApplied: economic.ranking_applied === true,
    provenance: hasValue(economic.provenance) ? String(economic.provenance) : null,
    proofState: hasValue(economic.proof_state) ? String(economic.proof_state) : null,
  };
}

export function currentOffersFromResponse(result) {
  if (Array.isArray(result?.offers)) return result.offers;
  if (Array.isArray(result?.request?.current_verified_alternatives)) {
    return result.request.current_verified_alternatives;
  }
  return [];
}

export function currentProposalState(request, offers = []) {
  const proposal = request?.proposal;
  if (!proposal) return { state: "none", proposal: null, offer: null };
  const offer = offers.find((item) => item.station_id === proposal.station_id) || null;
  const current = Boolean(
    proposal.request_id === request.request_id &&
    proposal.station_id === request.accepted_station_id &&
    proposal.source_version &&
    proposal.source_version === offer?.source_version &&
    request.current_workflow?.stage === "ACTION_PROPOSAL_READY" &&
    proposal.non_binding === true
  );
  return { state: current ? "current" : "invalidated", proposal, offer };
}

export function currentSourceVersion(offers = []) {
  const versions = [...new Set(offers.map((offer) => offer?.source_version).filter(Boolean))];
  return versions.length === 1 ? versions[0] : null;
}

function backendStep(request, stage) {
  return request?.workflow_steps?.find((step) => step.stage === stage)?.status || null;
}

function passedBackendStep(request, stage) {
  return ["completed", "current"].includes(backendStep(request, stage));
}

export function verifiedDecisionRail(request, offers = [], operation = null, pendingStationId = null) {
  const proposal = currentProposalState(request, offers);
  const verified = offers.some((offer) => offer.status === "VERIFIED_FEASIBLE");
  const accepting = operation === "acceptance";
  const recommendationRunning = operation === "recommendation";
  const choicePassed = passedBackendStep(request, "EXPLICIT_ACCEPTANCE") && Boolean(request?.accepted_station_id);
  const revalidationPassed = passedBackendStep(request, "CHECKING_LATEST_STATE") ||
    passedBackendStep(request, "VERIFIED_AFTER_REVALIDATION");
  return [
    {
      stage: "REQUEST",
      label: "Yêu cầu hiện hành",
      authority: "DRIVER / AGENT",
      status: request ? "passed" : recommendationRunning ? "running" : "pending",
    },
    {
      stage: "OPTIMIZER",
      label: "Phương án từ bộ tối ưu",
      authority: "OPTIMIZER",
      status: verified ? "passed" : recommendationRunning ? "running" : request ? "blocked" : "pending",
    },
    {
      stage: "VERIFIER",
      label: "Bằng chứng khả thi",
      authority: "VERIFIER",
      status: verified ? "passed" : recommendationRunning ? "running" : request ? "blocked" : "pending",
    },
    {
      stage: "DRIVER CHOICE",
      label: choicePassed
        ? `Bạn đã chọn ${stationName(request.accepted_station_id)}`
        : pendingStationId
          ? `Bạn đã chọn ${stationName(pendingStationId)}`
          : "Chờ lựa chọn rõ ràng",
      authority: "DRIVER",
      status: choicePassed ? "passed" : accepting && pendingStationId ? "running" : "pending",
    },
    {
      stage: "LATEST STATE",
      label: revalidationPassed ? "Đã kiểm tra trạng thái mới nhất" : "Latest-state revalidation",
      authority: "RUNTIME + WORKFLOW",
      status: revalidationPassed ? "passed" : accepting ? "running" : "pending",
    },
    {
      stage: "ACTION PROPOSAL",
      label: proposal.state === "current" ? "ActionProposal sẵn sàng" : "Chưa có đề xuất hiện hành",
      authority: "WORKFLOW",
      status: proposal.state === "current" ? "passed" : proposal.state === "invalidated" ? "stale" : "pending",
    },
  ];
}

export function isRecoveryState(snapshot, request = snapshot?.request) {
  return Boolean(
    snapshot?.mode === "fault" ||
    request?.status === "RECOVERY_REQUIRED" ||
    request?.current_operational_state?.service_status === "DISRUPTED"
  );
}

export function recoveryDecisionRail(snapshot, request, offers = [], operation = null, pendingStationId = null) {
  const proposal = currentProposalState(request, offers);
  const recovery = isRecoveryState(snapshot, request);
  const disrupted = request?.current_operational_state?.service_status === "DISRUPTED";
  const verified = offers.length > 0 && offers.every((offer) => offer.status === "VERIFIED_FEASIBLE");
  const accepting = operation === "acceptance";
  const freshAccepted = proposal.state === "current";
  return [
    { stage: "FAULT", label: recovery ? "Runtime fault đã ghi nhận" : "Đang chờ Runtime phản hồi", authority: "RUNTIME", status: recovery ? "passed" : operation === "fault" ? "running" : "pending" },
    { stage: "DISRUPTED", label: "Phiên bị ảnh hưởng", authority: "RUNTIME + WORKFLOW", status: disrupted ? "passed" : recovery ? "running" : "pending" },
    { stage: "ALTERNATIVES", label: offers.length ? "Phương án thay thế đã xuất bản" : "Đang đánh giá phương án thay thế", authority: "WORKFLOW", status: offers.length ? "passed" : operation === "fault" ? "running" : recovery ? "blocked" : "pending" },
    { stage: "VERIFIED", label: verified ? "Fresh alternatives đã xác minh" : "Chờ bằng chứng mới", authority: "VERIFIER", status: verified ? "passed" : operation === "fault" ? "running" : recovery ? "blocked" : "pending" },
    { stage: "FRESH ACCEPTANCE", label: freshAccepted ? `Bạn đã chọn lại ${stationName(request.accepted_station_id)}` : pendingStationId ? `Bạn đã chọn lại ${stationName(pendingStationId)}` : "Bạn cần chọn lại", authority: "DRIVER", status: freshAccepted ? "passed" : accepting && pendingStationId ? "running" : "pending" },
    { stage: "REVALIDATION", label: freshAccepted ? "Đã xác minh lại trên latest state" : "Chờ fresh acceptance", authority: "VERIFIER + WORKFLOW", status: freshAccepted ? "passed" : accepting ? "running" : "pending" },
    { stage: "NEW ACTION PROPOSAL", label: freshAccepted ? "ActionProposal mới sẵn sàng" : "Chưa có proposal mới", authority: "WORKFLOW", status: freshAccepted ? "passed" : proposal.state === "invalidated" ? "stale" : "pending" },
  ];
}

export function affectedSessionFromSnapshot(snapshot, requestId) {
  for (const station of snapshot?.stations || []) {
    const session = (station.affected_work || station.sessions || []).find((item) => item?.request_id === requestId);
    if (session) {
      const charger = (station.chargers || []).find((item) => item.id === session.charger_id);
      return {
        ...session,
        station_id: station.id,
        current_minute: station.current_minute,
        charger_status: charger?.status || null,
      };
    }
  }
  return null;
}

export function isWhyUtterance(utterance) {
  return /\bwhy\b|tại sao/i.test(String(utterance || ""));
}

export function normalizeWhyUtterance(utterance) {
  const text = String(utterance || "").trim();
  const shortStation = text.match(/^(?:why|tại sao)\s+([abc])\s*\??$/i);
  if (!shortStation) return text;
  return `Tại sao Trạm ${shortStation[1].toUpperCase()}?`;
}

export function buildStructuredUtterance({ energy, deadline, connector, preference, station }) {
  const base = `I need ${energy} kWh before ${deadline}, ${connector}`;
  if (preference === "ONLY" && station) {
    return `${base}, only ${stationName(station)}.`;
  }
  if (preference === "PREFER" && station) {
    return `${base}, prefer ${stationName(station)}.`;
  }
  return `${base}.`;
}

export function productResponseKind(result) {
  if (result?.clarification || result?.request?.status === "CLARIFICATION_REQUIRED") return "clarification";
  if (
    result?.request?.status === "SAFE_FAILURE" ||
    (["PROVEN_INFEASIBLE", "UNRESOLVED"].includes(result?.verdict) && currentOffersFromResponse(result).length === 0)
  ) return "safe-failure";
  if (result?.outcome?.kind === "CLARIFICATION_REQUIRED") return "clarification";
  if (result?.outcome?.proposal || result?.request?.proposal) return "proposal";
  return "response";
}

export function agentMessageForResponse(result, offers = currentOffersFromResponse(result)) {
  if (result?.clarification) {
    return `P-036 cần thêm thông tin để đánh giá phương án. ${result.clarification}`;
  }
  if (result?.verdict === "PROVEN_INFEASIBLE" && offers.length === 0) {
    return "Hiện chưa có phương án đã xác minh để đề xuất. Các phương án được đánh giá đã được chứng minh không đáp ứng ràng buộc hiện hành; bạn có thể điều chỉnh thời hạn hoặc yêu cầu sạc rồi thử lại.";
  }
  if (result?.verdict === "UNRESOLVED" && offers.length === 0) {
    return "Hiện chưa có phương án đủ bằng chứng để đề xuất. Chưa đủ bằng chứng không có nghĩa là phương án đã được chứng minh không khả thi; bạn có thể điều chỉnh yêu cầu rồi thử lại.";
  }
  if (result?.request?.status === "SAFE_FAILURE") {
    return "Hiện chưa có phương án đủ bằng chứng để đề xuất. Bạn có thể điều chỉnh thời hạn hoặc yêu cầu sạc rồi thử lại.";
  }
  const proposal = result?.outcome?.proposal || result?.request?.proposal;
  if (proposal) {
    return `Bạn đã chọn ${stationName(proposal.station_id)}. Workflow đã đọc trạng thái mới nhất, Verifier đã xác minh lại và tạo một ActionProposal không ràng buộc.`;
  }
  if (result?.reply && !String(result.reply).startsWith("request_id=")) return result.reply;
  if (result?.outcome?.reply && !String(result.outcome.reply).includes("request_id=")) return result.outcome.reply;
  if (offers.length > 0) {
    return `Đã nhận ${offers.length} phương án hiện hành từ Product. Hãy xem bằng chứng và các khác biệt bên dưới.`;
  }
  return "Product đã cập nhật trạng thái yêu cầu nhưng chưa xuất bản phương án hiện hành.";
}

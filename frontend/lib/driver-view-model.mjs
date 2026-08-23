import { formatClockMinute } from "./time-view-model.mjs";

export const DRIVER_REQUEST_ID = "RQ-1042";

const OFFER_STATUS = {
  VERIFIED_FEASIBLE: {
    label: "Đã kiểm tra khả năng phục vụ",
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
  ACTION_PROPOSAL_READY: "Phương án đã sẵn sàng để xem xét",
  RECOVERY_REQUIRED: "Cần xem xét phương án thay thế",
  NO_VERIFIED_ALTERNATIVE: "Chưa có phương án thay thế đủ bằng chứng",
};

export function hasValue(value) {
  return value !== null && value !== undefined && value !== "";
}

export function formatMinute(minute) {
  return formatClockMinute(minute);
}

export function formatTravel(minutes) {
  return Number.isFinite(minutes) ? `Khoảng ${minutes} phút di chuyển` : null;
}

const VI_NUMBER = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const VI_DONG = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 });

export function formatDriverNumber(value, unit, maximumFractionDigits = 1) {
  if (!hasValue(value)) return null;
  const number = Number(value);
  if (!Number.isFinite(number)) return null;
  const formatted = maximumFractionDigits === 1
    ? VI_NUMBER.format(number)
    : new Intl.NumberFormat("vi-VN", { maximumFractionDigits }).format(number);
  return `${formatted} ${unit}`;
}

export function formatDriverMoney(value, currency) {
  if (!hasValue(value) || !hasValue(currency)) return null;
  const number = Number(value);
  if (!Number.isFinite(number)) return null;
  if (String(currency).toUpperCase() === "VND") return `${VI_DONG.format(Math.round(number))} đ`;
  return `${String(value)} ${currency}`;
}

export function googleMapsDirectionsUrl({ origin, destination, destinationLabel } = {}) {
  const destinationCoordinates = Number.isFinite(destination?.latitude) && Number.isFinite(destination?.longitude)
    ? `${destination.latitude},${destination.longitude}`
    : destinationLabel;
  if (!destinationCoordinates) return null;
  const params = new URLSearchParams({ api: "1", destination: destinationCoordinates, travelmode: "driving" });
  if (Number.isFinite(origin?.latitude) && Number.isFinite(origin?.longitude)) {
    params.set("origin", `${origin.latitude},${origin.longitude}`);
  }
  return `https://www.google.com/maps/dir/?${params.toString()}`;
}

export function evidenceSourceLabel(value) {
  const labels = {
    PURE_SYNTHETIC: "Dữ liệu mô phỏng",
    CALIBRATED_SYNTHETIC: "Dữ liệu mô phỏng đã hiệu chỉnh",
  };
  return labels[value] || (value ? "Nguồn dữ liệu đã ghi nhận" : "Không có thông tin");
}

export function proofStateLabel(value) {
  const labels = {
    EVIDENCE_ONLY: "Chỉ dựa trên bằng chứng đã ghi nhận",
    EXISTING_COMPLETION: "Dựa trên phiên sạc đang hoàn tất",
  };
  return labels[value] || (value ? "Đã ghi nhận bằng chứng" : "Không có thông tin");
}

export function runtimePhaseLabel(value) {
  const labels = {
    WAITING: "Đang chờ kết nối xe",
    CONNECTED_CHARGING: "Đang sạc",
    CONNECTED_COMPLETE: "Đã sạc xong, xe chưa rời trạm",
    BLOCKED_BY_FAULT: "Bị gián đoạn do lỗi",
    VEHICLE_DEPARTED: "Xe đã rời trạm",
  };
  return labels[value] || (value ? "Đang được hệ thống xử lý" : "Chưa bắt đầu");
}

export function serviceStatusLabel(value) {
  const labels = {
    PROTECTED: "Đang được bảo vệ",
    DISRUPTED: "Bị gián đoạn",
  };
  return labels[value] || (value ? "Đang được theo dõi" : "Không có thông tin");
}

export function stationName(stationId) {
  if (!stationId) return "Trạm chưa xác định";
  return `Trạm ${String(stationId).replace("station-", "").toUpperCase()}`;
}

export function offerStatusMeta(status) {
  return OFFER_STATUS[status] || {
    label: status ? "Đang cập nhật khả năng phục vụ" : "Chưa có trạng thái",
    tone: "neutral",
    description: "Hệ thống chưa cung cấp diễn giải bổ sung cho trạng thái này.",
  };
}

export function requestStatusLabel(status) {
  return REQUEST_STATUS[status] || (status ? "Trạng thái đang được cập nhật" : "Chưa có yêu cầu");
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
      stageLabel: "YÊU CẦU",
      label: "Yêu cầu hiện tại",
      authority: "NGƯỜI LÁI / TRỢ LÝ",
      status: request ? "passed" : recommendationRunning ? "running" : "pending",
    },
    {
      stage: "OPTIMIZER",
      stageLabel: "TÌM PHƯƠNG ÁN",
      label: "Đã tìm được phương án phù hợp",
      authority: "BỘ TỐI ƯU",
      status: verified ? "passed" : recommendationRunning ? "running" : request ? "blocked" : "pending",
    },
    {
      stage: "VERIFIER",
      stageLabel: "KIỂM TRA KHẢ NĂNG PHỤC VỤ",
      label: "Đã kiểm tra khả năng phục vụ",
      authority: "BỘ KIỂM CHỨNG",
      status: verified ? "passed" : recommendationRunning ? "running" : request ? "blocked" : "pending",
    },
    {
      stage: "DRIVER CHOICE",
      stageLabel: "LỰA CHỌN CỦA BẠN",
      label: choicePassed
        ? `Bạn đã chọn ${stationName(request.accepted_station_id)}`
        : pendingStationId
          ? `Bạn đã chọn ${stationName(pendingStationId)}`
          : "Chờ lựa chọn rõ ràng",
      authority: "NGƯỜI LÁI",
      status: choicePassed ? "passed" : accepting && pendingStationId ? "running" : "pending",
    },
    {
      stage: "LATEST STATE",
      stageLabel: "TRẠNG THÁI MỚI NHẤT",
      label: revalidationPassed ? "Đã kiểm tra trạng thái mới nhất" : "Chờ kiểm tra trạng thái mới nhất",
      authority: "HỆ THỐNG VẬN HÀNH + QUY TRÌNH",
      status: revalidationPassed ? "passed" : accepting ? "running" : "pending",
    },
    {
      stage: "ACTION PROPOSAL",
      stageLabel: "PHƯƠNG ÁN TIẾP THEO",
      label: proposal.state === "current" ? "Phương án đã sẵn sàng để xem xét" : "Chưa có phương án tiếp theo",
      authority: "QUY TRÌNH",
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
    { stage: "FAULT", stageLabel: "GHI NHẬN LỖI", label: recovery ? "Đã ghi nhận lỗi bộ sạc" : "Đang chờ hệ thống vận hành phản hồi", authority: "HỆ THỐNG VẬN HÀNH", status: recovery ? "passed" : operation === "fault" ? "running" : "pending" },
    { stage: "DISRUPTED", stageLabel: "PHIÊN BỊ ẢNH HƯỞNG", label: "Phiên sạc bị ảnh hưởng", authority: "HỆ THỐNG VẬN HÀNH + QUY TRÌNH", status: disrupted ? "passed" : recovery ? "running" : "pending" },
    { stage: "ALTERNATIVES", stageLabel: "PHƯƠNG ÁN THAY THẾ", label: offers.length ? "Đã có phương án thay thế" : "Đang đánh giá phương án thay thế", authority: "QUY TRÌNH", status: offers.length ? "passed" : operation === "fault" ? "running" : recovery ? "blocked" : "pending" },
    { stage: "VERIFIED", stageLabel: "KIỂM TRA KHẢ NĂNG PHỤC VỤ", label: verified ? "Đã kiểm tra các phương án thay thế" : "Chờ bằng chứng mới", authority: "BỘ KIỂM CHỨNG", status: verified ? "passed" : operation === "fault" ? "running" : recovery ? "blocked" : "pending" },
    { stage: "FRESH ACCEPTANCE", stageLabel: "LỰA CHỌN LẠI", label: freshAccepted ? `Bạn đã chọn lại ${stationName(request.accepted_station_id)}` : pendingStationId ? `Bạn đã chọn lại ${stationName(pendingStationId)}` : "Bạn cần chọn lại", authority: "NGƯỜI LÁI", status: freshAccepted ? "passed" : accepting && pendingStationId ? "running" : "pending" },
    { stage: "REVALIDATION", stageLabel: "KIỂM TRA LẠI", label: freshAccepted ? "Đã kiểm tra lại trạng thái mới nhất" : "Chờ bạn xác nhận lựa chọn mới", authority: "BỘ KIỂM CHỨNG + QUY TRÌNH", status: freshAccepted ? "passed" : accepting ? "running" : "pending" },
    { stage: "NEW ACTION PROPOSAL", stageLabel: "PHƯƠNG ÁN TIẾP THEO", label: freshAccepted ? "Phương án mới đã sẵn sàng để xem xét" : "Chưa có phương án mới", authority: "QUY TRÌNH", status: freshAccepted ? "passed" : proposal.state === "invalidated" ? "stale" : "pending" },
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

function clarificationCopy(value, explicitFields = []) {
  const text = String(value || "");
  if (/identify the exact current station/i.test(text)) {
    return "Vui lòng cho biết chính xác trạm bạn muốn hỏi.";
  }
  const fieldText = text.match(/recommendation can be requested:\s*(.+)$/i)?.[1];
  const requestedFields = explicitFields.length ? explicitFields : fieldText?.split(",").map((field) => field.trim()) || [];
  if (requestedFields.length) {
    const fieldLabels = {
      current_minute: "thời điểm hiện tại",
      charger_availability: "tình trạng bộ sạc",
      travel_times: "thời gian di chuyển",
      origin_id: "vị trí hiện tại hoặc địa chỉ xuất phát",
      station_constraint_strength: "trạm đó là bắt buộc hay chỉ được ưu tiên",
      required_energy_kwh: "mẫu xe và mức pin hiện tại/mục tiêu, hoặc số kWh cần sạc",
      energy_deadline_minute: "ngày giờ cần sạc xong",
      max_power_kw: "mẫu xe để xác định công suất sạc phù hợp",
      connector_type: "mẫu xe để xác định chuẩn đầu sạc",
      location_coordinates: "địa chỉ chi tiết hơn hoặc vị trí từ trình duyệt",
    };
    const fields = requestedFields.map((field) => fieldLabels[field] || "thông tin còn thiếu");
    return `Mình đã ghi nhớ các thông tin trước. Bạn cho mình biết thêm: ${[...new Set(fields)].join("; ")}.`;
  }
  return "Mình cần thêm thông tin để đánh giá phương án. Bạn có thể bổ sung mẫu xe, mức pin, hạn hoàn tất hoặc vị trí xuất phát.";
}

export function agentMessageForResponse(result, offers = currentOffersFromResponse(result), explainCurrentOffer = false) {
  if (result?.clarification) {
    return clarificationCopy(result.clarification, result.clarification_fields || []);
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
    return `Bạn đã chọn ${stationName(proposal.station_id)}. Hệ thống vận hành đã đọc trạng thái mới nhất, bộ kiểm chứng đã kiểm tra lại và chuẩn bị một phương án không ràng buộc.`;
  }
  const explanation = result?.reply || result?.outcome?.reply;
  if (explainCurrentOffer && explanation && String(explanation).includes("VERIFIED_FEASIBLE")) {
    const explainedOffer = offers.find((offer) => String(explanation).includes(offer.station_id)) || offers[0];
    if (explainedOffer) {
      const economics = economicEvidence(explainedOffer);
      const parts = [
        `${stationName(explainedOffer.station_id)} đã được kiểm tra khả năng phục vụ`,
        formatTravel(explainedOffer.travel_minutes),
        explainedOffer.charger_id ? `bộ sạc ${explainedOffer.charger_id}` : null,
        formatMinute(explainedOffer.completion_minute) ? `dự kiến hoàn tất lúc ${formatMinute(explainedOffer.completion_minute)}` : null,
      ].filter(Boolean);
      const cost = economics ? ` Chi phí điện ước tính là ${formatDriverMoney(economics.cost, economics.currency)}.` : "";
      return `${parts.join(" · ")}.${cost} Giải thích này chỉ áp dụng cho phương án đang hiển thị.`;
    }
  }
  if (offers.length > 0) {
    return `Đã tìm thấy ${offers.length} phương án hiện tại. Hãy xem thời gian, chi phí và bằng chứng kiểm tra bên dưới.`;
  }
  return "Hệ thống đã cập nhật yêu cầu nhưng chưa có phương án để hiển thị.";
}

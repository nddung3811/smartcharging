"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Shell } from "../../components/Shell";
import {
  ConversationPanel,
  CurrentDecision,
  StructuredRequestDisclosure,
} from "../../components/driver/DriverCore";
import {
  ActionProposalArtifact,
  DemoControls,
  FaultNotice,
  VerifiedDecisionRail,
} from "../../components/driver/DriverWorkflow";
import {
  ChargingLifecycle,
  VehicleLocationSetup,
} from "../../components/driver/DriverIntegration";
import { RecommendationOverlay } from "../../components/driver/RecommendationOverlay";
import styles from "../../components/driver/DriverCore.module.css";
import { productApi } from "../../lib/api";
import {
  createDurableDriverRequest,
  continueDurableConversation,
  driverSessionApi,
  explainDurableOffer,
  listDurableDriverRequests,
  resetDurableDriverDemo,
  setDurableDriverLocation,
  waitForDurableOptimization,
} from "../../lib/driver-session";
import {
  agentMessageForResponse,
  buildStructuredUtterance,
  currentOffersFromResponse,
  isWhyUtterance,
  productResponseKind,
  isRecoveryState,
  stationName,
} from "../../lib/driver-view-model.mjs";

// Product compatibility keys covered elsewhere: Travel, Estimated arrival, Charging start,
// Estimated completion, workflow_steps, non-binding.

const INITIAL_STRUCTURED_REQUEST = {
  energy: "20",
  deadline: "18:00",
  connector: "CCS2",
  preference: "ANY",
  station: "",
};

function clearedBusinessState(previous) {
  return {
    ...(previous || {}),
    request: null,
    offers: [],
    reply: null,
    clarification: null,
    verdict: null,
  };
}

export default function DriverPage() {
  const [data, setData] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [structured, setStructured] = useState(INITIAL_STRUCTURED_REQUEST);
  const [busy, setBusy] = useState(false);
  const [initializing, setInitializing] = useState(true);
  const [operation, setOperation] = useState(null);
  const [error, setError] = useState("");
  const [lastAttempt, setLastAttempt] = useState(null);
  const [pendingChoice, setPendingChoice] = useState(null);
  const [announcement, setAnnouncement] = useState("");
  const [locationResult, setLocationResult] = useState(null);
  const [selectedMapStationId, setSelectedMapStationId] = useState(null);
  const [resetToken, setResetToken] = useState(0);
  const [activeRequestId, setActiveRequestId] = useState(null);
  const [durableRequest, setDurableRequest] = useState(null);
  const [requestHistory, setRequestHistory] = useState([]);
  const [setupExpanded, setSetupExpanded] = useState(true);
  const messageSequence = useRef(0);
  const requestSequence = useRef(0);

  const appendMessage = useCallback((role, text, kind = "response", evidence = false) => {
    messageSequence.current += 1;
    setMessages((current) => [
      ...current,
      { id: `${role}-${messageSequence.current}`, role, text, kind, evidence },
    ]);
  }, []);

  const applyProductResult = useCallback((result) => {
    const offers = currentOffersFromResponse(result);
    setData((previous) => ({
      ...(previous || {}),
      request: result.request || null,
      offers,
      reply: result.reply ?? result.outcome?.reply ?? null,
      clarification: result.clarification ?? null,
      verdict: result.verdict ?? result.outcome?.verdict ?? null,
    }));
    return offers;
  }, []);

  const refresh = useCallback(async () => {
    const sequence = ++requestSequence.current;
    setInitializing(true);
    setError("");
    try {
      const [snapshot, requestHistory] = await Promise.all([
        productApi("/api/product/snapshot"),
        listDurableDriverRequests(),
      ]);
      if (sequence !== requestSequence.current) return;
      const latestDurable = requestHistory.at(-1) || null;
      const persistedOffers = latestDurable?.projection?.offers || [];
      const persistedLocation = latestDurable?.projection?.location_result || null;
      setRequestHistory(requestHistory);
      const currentRequest = snapshot.request?.request_id === latestDurable?.request_id
        ? snapshot.request
        : latestDurable;
      setActiveRequestId(currentRequest?.request_id || null);
      setDurableRequest(latestDurable);
      setData({
        ...snapshot,
        request: currentRequest,
        offers: latestDurable ? persistedOffers : (currentRequest === snapshot.request ? snapshot.offers : []),
      });
      if (persistedLocation) {
        setLocationResult({ ...persistedLocation, offers: persistedOffers });
        setSelectedMapStationId(persistedOffers[0]?.station_id || null);
      } else if (!currentRequest) {
        setLocationResult(null);
        setSelectedMapStationId(null);
      } else if (latestDurable) {
        setLocationResult(null);
        setSelectedMapStationId(null);
      }
      setMessages((current) => {
        if (!currentRequest) return [];
        if (current.length > 0 || !currentRequest.utterance) return current;
        const transcript = Array.isArray(currentRequest.conversation)
          ? currentRequest.conversation
          : Array.isArray(currentRequest.projection?.conversation)
            ? currentRequest.projection.conversation
          : [];
        if (transcript.length) {
          return transcript.map((message) => {
            messageSequence.current += 1;
            const role = message.role === "assistant" ? "agent" : "driver";
            return {
              id: `${role}-${messageSequence.current}`,
              role,
              text: message.text || message.content,
              kind: role === "driver" ? "request" : "response",
              evidence: false,
            };
          });
        }
        messageSequence.current += 1;
        return [{ id: `driver-${messageSequence.current}`, role: "driver", text: currentRequest.utterance, kind: "request", evidence: false }];
      });
      setLastAttempt(null);
    } catch (requestError) {
      if (sequence !== requestSequence.current) return;
      setData((previous) => clearedBusinessState(previous));
      setError(requestError instanceof Error ? requestError.message : "Không thể tải trạng thái yêu cầu.");
      setLastAttempt({ type: "refresh" });
    } finally {
      if (sequence === requestSequence.current) setInitializing(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (!activeRequestId || !["SUBMITTED", "OPTIMIZING", "REVALIDATING"].includes(durableRequest?.status)) return undefined;
    let cancelled = false;
    const syncPersistedResult = async () => {
      try {
        const persisted = await driverSessionApi(`/api/product/v2/driver/requests/${activeRequestId}`);
        if (cancelled) return;
        const persistedOffers = persisted.projection?.offers || [];
        setDurableRequest(persisted);
        setRequestHistory((current) => current.map((item) => (
          item.request_id === persisted.request_id ? persisted : item
        )));
        setData((previous) => ({ ...(previous || {}), request: persisted, offers: persistedOffers }));
        if (persisted.projection?.location_result) {
          setLocationResult({ ...persisted.projection.location_result, offers: persistedOffers });
          setSelectedMapStationId((current) => current || persistedOffers[0]?.station_id || null);
        }
      } catch {
        // The explicit refresh/error path remains responsible for user-facing transport errors.
      }
    };
    const timer = globalThis.setInterval(syncPersistedResult, 2_000);
    return () => {
      cancelled = true;
      globalThis.clearInterval(timer);
    };
  }, [activeRequestId, durableRequest?.status]);

  async function submitChat(utterance, { appendUser = true } = {}) {
    const visibleUtterance = String(utterance || "").trim();
    if (!visibleUtterance || busy) return;
    const why = isWhyUtterance(visibleUtterance);
    const nextOperation = why ? "why" : "recommendation";
    const sequence = ++requestSequence.current;

    if (appendUser) appendMessage("driver", visibleUtterance, why ? "why" : "request");
    if (!why) {
      setData((previous) => clearedBusinessState(previous));
      setLocationResult(null);
      setSelectedMapStationId(null);
    }
    if (!why) setPendingChoice(null);
    setAnnouncement("");
    setBusy(true);
    setOperation(nextOperation);
    setError("");
    setLastAttempt({ type: "chat", utterance: visibleUtterance });

    try {
      let requestId = activeRequestId;
      const canContinueCurrent = Boolean(
        requestId
        && durableRequest?.request_id === requestId
        && !(durableRequest.projection?.offers || []).length
      );
      if (!why && !canContinueCurrent) {
        const durable = await createDurableDriverRequest(visibleUtterance, { deferOptimization: true });
        setMessages((current) => current.slice(-1));
        requestId = durable.request_id;
        setActiveRequestId(requestId);
        setDurableRequest(durable);
        setRequestHistory((current) => [...current.filter((item) => item.request_id !== durable.request_id), durable]);
      }
      if (!requestId) throw new Error("Chưa có yêu cầu sạc hiện hành để giải thích.");
      const result = await continueDurableConversation(requestId, visibleUtterance);
      if (sequence !== requestSequence.current) return;
      const persisted = result.request;
      const persistedOffers = persisted.projection?.offers || [];
      setDurableRequest(persisted);
      setRequestHistory((current) => [...current.filter((item) => item.request_id !== persisted.request_id), persisted]);
      setData((previous) => ({ ...(previous || {}), request: persisted, offers: persistedOffers }));
      appendMessage(
        "agent",
        result.assistant.reply,
        result.assistant.missing_fields?.length ? "clarification" : "response",
        Boolean(why && persistedOffers.length),
      );
    } catch (requestError) {
      if (sequence !== requestSequence.current) return;
      setData((previous) => clearedBusinessState(previous));
      setError(requestError instanceof Error ? requestError.message : "Không thể gửi yêu cầu tới P-036.");
    } finally {
      if (sequence === requestSequence.current) {
        setBusy(false);
        setOperation(null);
      }
    }
  }

  async function acceptOffer(stationId, { appendUser = true } = {}) {
    if (busy) return;
    if (appendUser) appendMessage("driver", `Chọn ${stationName(stationId)}`, "acceptance");
    const sequence = ++requestSequence.current;
    setPendingChoice(stationId);
    setBusy(true);
    setOperation("acceptance");
    setError("");
    setLastAttempt(null);
    try {
      const requestId = request?.request_id || activeRequestId;
      if (!requestId) throw new Error("Chưa có yêu cầu sạc hiện hành để chọn trạm.");
      if (durableRequest?.request_id === requestId) {
        const persistedSelection = await driverSessionApi(`/api/product/v2/driver/requests/${requestId}/selection`, {
          method: "POST",
          headers: { "Idempotency-Key": `selection-${requestId}-${stationId}-${durableRequest.version}` },
          body: JSON.stringify({ station_id: stationId, expected_version: durableRequest.version }),
        });
        setDurableRequest(persistedSelection);
        setRequestHistory((current) => current.map((item) => (
          item.request_id === persistedSelection.request_id ? persistedSelection : item
        )));
      }
      const result = await productApi(`/api/product/driver/requests/${requestId}/accept`, {
        method: "POST",
        body: JSON.stringify({ utterance: `Accept ${stationId}` }),
      });
      if (sequence !== requestSequence.current) return;
      const offers = applyProductResult(result);
      appendMessage("agent", agentMessageForResponse(result, offers), productResponseKind(result));
    } catch (requestError) {
      if (sequence !== requestSequence.current) return;
      setData((previous) => clearedBusinessState(previous));
      setError(`${requestError instanceof Error ? requestError.message : "Không thể gửi lựa chọn để kiểm tra."} Hãy tải lại trạng thái hiện tại; hệ thống sẽ không tự gửi lại lựa chọn của bạn.`);
      setLastAttempt({ type: "refresh" });
    } finally {
      if (sequence === requestSequence.current) {
        setBusy(false);
        setOperation(null);
        setPendingChoice(null);
      }
    }
  }

  async function submitLocationRecommendation({ derived, location, vehicle, energyDeadlineAt }) {
    if (busy || !derived || !location) return;
    const sequence = ++requestSequence.current;
    setData((previous) => clearedBusinessState(previous));
    setMessages((current) => [
      ...current,
      { id: `driver-${++messageSequence.current}`, role: "driver", text: `Tìm trạm từ vị trí hiện tại cho ${vehicle?.manufacturer || "xe"} ${vehicle?.model || ""}.`, kind: "request", evidence: false },
    ]);
    setBusy(true);
    setOperation("recommendation");
    setError("");
    setLastAttempt(null);
    setLocationResult(null);
    setSelectedMapStationId(null);
    try {
      const canUseConversationDraft = Boolean(
        durableRequest?.request_id === activeRequestId
        && !(durableRequest.projection?.offers || []).length
        && !durableRequest.projection?.canonical_request
      );
      const durable = canUseConversationDraft
        ? durableRequest
        : await createDurableDriverRequest(
          `Tìm trạm từ vị trí hiện tại cho ${vehicle?.manufacturer || "xe"} ${vehicle?.model || ""}.`,
        );
      setActiveRequestId(durable.request_id);
      setDurableRequest(durable);
      setRequestHistory((current) => [...current.filter((item) => item.request_id !== durable.request_id), durable]);
      const queued = await setDurableDriverLocation(durable.request_id, durable.version, {
        latitude: location.latitude,
        longitude: location.longitude,
        connector_type: derived.connector_type,
        required_energy_kwh: derived.required_energy_kwh,
        max_power_kw: derived.max_charge_power_kw,
        energy_deadline_at: energyDeadlineAt,
        candidate_limit: 10,
      });
      setDurableRequest(queued);
      const persisted = await waitForDurableOptimization(durable.request_id);
      if (sequence !== requestSequence.current) return;
      const result = {
        ...(persisted.projection?.location_result || {}),
        offers: persisted.projection?.offers || [],
      };
      setDurableRequest(persisted);
      setRequestHistory((current) => current.map((item) => (
        item.request_id === persisted.request_id ? persisted : item
      )));
      setData((previous) => ({
        ...(previous || {}),
        request: persisted,
        offers: result.offers,
      }));
      setLocationResult(result);
      setSelectedMapStationId(result.offers?.[0]?.station_id || null);
      if (persisted.status === "OPTIMIZING") {
        appendMessage("agent", "Yêu cầu đã được lưu và vẫn đang tối ưu. Kết quả sẽ tiếp tục cập nhật từ trạng thái đã lưu.", "response");
      } else {
        appendMessage("agent", `P-036 đã đánh giá ${result.candidate_count || 0} trạm theo thời gian di chuyển đường bộ và chỉ hiển thị phương án đã kiểm tra khả năng phục vụ.`, "response");
      }
    } catch (requestError) {
      if (sequence !== requestSequence.current) return;
      setData((previous) => clearedBusinessState(previous));
      setLocationResult(null);
      setError(requestError instanceof Error ? requestError.message : "Không thể đánh giá trạm từ vị trí hiện tại.");
      setLastAttempt({ type: "refresh" });
    } finally {
      if (sequence === requestSequence.current) {
        setBusy(false);
        setOperation(null);
      }
    }
  }

  async function runChargingAction(action, payload) {
    if (busy || !request?.request_id) return;
    const sequence = ++requestSequence.current;
    setBusy(true);
    setOperation(`charging-${action}`);
    setError("");
    setLastAttempt(null);
    try {
      const endpoint = action === "observe" ? "observation" : action;
      const result = await productApi(`/api/product/driver/requests/${request.request_id}/charging/${endpoint}`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const snapshot = await productApi("/api/product/snapshot");
      if (sequence !== requestSequence.current) return;
      setData(snapshot);
      const actionLabels = { admit: "mở phiên sạc", connect: "kết nối xe", observe: "cập nhật phiên sạc", depart: "xác nhận xe rời đi", fault: "ghi nhận lỗi bộ sạc" };
      appendMessage("agent", `Hệ thống vận hành đã ${actionLabels[action] || "cập nhật trạng thái"}.`, "response");
      if (result.session?.phase === "BLOCKED_BY_FAULT") setAnnouncement("Lỗi bộ sạc đã làm gián đoạn phiên. P-036 đang hiển thị phương án khôi phục hiện tại.");
    } catch (requestError) {
      if (sequence !== requestSequence.current) return;
      setError(requestError instanceof Error ? requestError.message : "Hệ thống vận hành không thể cập nhật trạng thái này.");
      setLastAttempt({ type: "refresh" });
    } finally {
      if (sequence === requestSequence.current) {
        setBusy(false);
        setOperation(null);
      }
    }
  }

  async function runDemoAction(action) {
    if (busy || initializing) return;
    const sequence = ++requestSequence.current;
    setBusy(true);
    setOperation(action);
    setError("");
    setAnnouncement("");
    setPendingChoice(null);
    setLastAttempt(null);
    try {
      const result = await productApi("/api/product/demo/control", {
        method: "POST",
        body: JSON.stringify({ action }),
      });
      if (sequence !== requestSequence.current) return;
      setData(result);
      if (action === "reset") {
        await resetDurableDriverDemo();
        setActiveRequestId(null);
        setDurableRequest(null);
        setRequestHistory([]);
        setMessages([]);
        setInput("");
        setLocationResult(null);
        setSelectedMapStationId(null);
        setResetToken((value) => value + 1);
        setLastAttempt(null);
        setAnnouncement("Dữ liệu thử nghiệm đã được đặt lại. Không còn yêu cầu, phương án, lựa chọn hoặc đề xuất hiện tại.");
      }
    } catch (requestError) {
      if (sequence !== requestSequence.current) return;
      setData((previous) => clearedBusinessState(previous));
      setError(`${requestError instanceof Error ? requestError.message : "Không thể cập nhật dữ liệu thử nghiệm."} Hãy tải lại trạng thái hiện tại; hệ thống sẽ không tự chạy lại thao tác trước.`);
      setLastAttempt({ type: "refresh" });
    } finally {
      if (sequence === requestSequence.current) {
        setBusy(false);
        setOperation(null);
      }
    }
  }

  function handleRetry() {
    if (!lastAttempt || busy) return;
    if (lastAttempt.type === "refresh") {
      refresh();
    } else if (lastAttempt.type === "chat") {
      submitChat(lastAttempt.utterance, { appendUser: false });
    }
  }

  function handleComposerSubmit(event) {
    event.preventDefault();
    const utterance = input.trim();
    if (!utterance) return;
    setInput("");
    submitChat(utterance);
  }

  function handleStructuredSubmit(event) {
    event.preventDefault();
    submitChat(buildStructuredUtterance(structured));
  }

  async function explainOffer(stationId) {
    const requestId = durableRequest?.request_id || activeRequestId;
    if (!requestId) throw new Error("Chưa có yêu cầu đã lưu để giải thích phương án.");
    return explainDurableOffer(requestId, stationId);
  }

  function selectHistoricalRequest(requestId) {
    const selected = requestHistory.find((item) => item.request_id === requestId);
    if (!selected) return;
    setActiveRequestId(selected.request_id);
    setDurableRequest(selected);
    const persistedOffers = selected.projection?.offers || [];
    const persistedLocation = selected.projection?.location_result || null;
    setLocationResult(persistedLocation ? { ...persistedLocation, offers: persistedOffers } : null);
    setSelectedMapStationId(persistedOffers[0]?.station_id || null);
    setData((previous) => ({ ...(previous || {}), request: selected, offers: persistedOffers }));
    const transcript = Array.isArray(selected.projection?.conversation)
      ? selected.projection.conversation
      : [{ role: "driver", content: selected.utterance }];
    setMessages(transcript.map((message) => {
      messageSequence.current += 1;
      const role = message.role === "assistant" ? "agent" : "driver";
      return {
        id: `${role}-${messageSequence.current}`,
        role,
        text: message.text || message.content,
        kind: role === "driver" ? "request" : "response",
        evidence: false,
      };
    }));
  }

  const request = data?.request || null;
  const interactionDisabled = busy || initializing;
  const offers = useMemo(() => {
    if (Array.isArray(data?.offers)) return data.offers;
    if (Array.isArray(request?.current_verified_alternatives)) return request.current_verified_alternatives;
    return [];
  }, [data?.offers, request?.current_verified_alternatives]);
  const recoveryActive = operation === "fault" || isRecoveryState(data, request);
  const conversationNeedsInput = Boolean(
    durableRequest?.projection?.conversation_context?.missing_fields?.length
  );
  const rememberedFacts = durableRequest?.projection?.conversation_context?.facts || null;
  const conversationDraft = rememberedFacts && Object.values(rememberedFacts).some(Boolean)
    ? rememberedFacts
    : null;
  const hasOperationalRequest = Boolean(
    durableRequest?.projection?.canonical_request
    || offers.length
    || ["SUBMITTED", "OPTIMIZING", "REVALIDATING"].includes(durableRequest?.status)
  );
  const activeCharging = (data?.charging_sessions || []).find((item) => item.request_id === request?.request_id) || null;
  const hasDecisionContent = Boolean(
    recoveryActive
    || hasOperationalRequest
    || request?.projection?.selection_intent?.station_id
    || request?.proposal
    || activeCharging
  );

  useEffect(() => {
    if (offers.length) setSetupExpanded(false);
  }, [offers.length]);

  const conversationPanel = (
    <ConversationPanel
      messages={messages}
      input={input}
      onInput={setInput}
      onSubmit={handleComposerSubmit}
      busy={busy}
      disabled={interactionDisabled}
      operation={operation}
      error={error}
      onRetry={handleRetry}
      canRetry={Boolean(lastAttempt)}
      onSuggestion={setInput}
    >
      <StructuredRequestDisclosure
        values={structured}
        onChange={(field, value) => setStructured((current) => ({ ...current, [field]: value }))}
        onSubmit={handleStructuredSubmit}
        disabled={interactionDisabled}
      />
    </ConversationPanel>
  );

  return (
    <Shell role="driver" onRefresh={refresh} refreshDisabled={interactionDisabled}>
      <div className={styles.driverPage}>
        <div className={styles.srOnly} role="status" aria-live="polite">{announcement}</div>
        <header className={styles.pageHeader}>
          <div>
            <span className="eyebrow">DÀNH CHO NGƯỜI LÁI · PHƯƠNG ÁN SẠC HIỆN TẠI</span>
            <h1>Tìm phương án sạc phù hợp với nhu cầu hiện tại</h1>
            <p>Cho P-036 biết nhu cầu của bạn để so sánh các phương án theo thời gian, khả năng phục vụ và chi phí điện ước tính.</p>
          </div>
          <div className={styles.pageHeaderMeta}>Phương án chưa giữ chỗ · Lựa chọn chưa phải cam kết bắt đầu phiên sạc</div>
        </header>

        {requestHistory.length > 1 && (
          <div className={styles.requestHistory}>
            <label htmlFor="driver-request-history">Yêu cầu đã lưu</label>
            <select
              id="driver-request-history"
              value={activeRequestId || ""}
              onChange={(event) => selectHistoricalRequest(event.target.value)}
              disabled={interactionDisabled}
            >
              {requestHistory.map((item, index) => (
                <option value={item.request_id} key={item.request_id}>
                  {`#${index + 1} · ${item.utterance}`}
                </option>
              ))}
            </select>
          </div>
        )}

        <div className={`${styles.driverLayout} ${recoveryActive ? styles.recoveryLayout : ""} ${offers.length && !recoveryActive ? styles.resultReadyLayout : ""} ${!hasDecisionContent ? styles.draftLayout : ""}`}>
          <div className={styles.conversationArea}>
            {offers.length && !setupExpanded ? (
              <section className={styles.collapsedSetup}>
                <div><span>YÊU CẦU ĐÃ LƯU</span><strong>Đang dùng xe, mức pin, vị trí và hạn hoàn tất của yêu cầu hiện tại</strong></div>
                <button type="button" onClick={() => setSetupExpanded(true)}>Thay đổi yêu cầu</button>
              </section>
            ) : (
              <VehicleLocationSetup
                onLocationRecommendation={submitLocationRecommendation}
                disabled={interactionDisabled}
                resetToken={resetToken}
                conversationDraft={conversationDraft}
              />
            )}
            {offers.length ? <details className={styles.conversationDisclosure}><summary>Trao đổi thêm với P-036</summary>{conversationPanel}</details> : conversationPanel}
          </div>

          {hasDecisionContent && <div className={styles.decisionArea}>
            <FaultNotice snapshot={data} request={request} offers={offers} operation={operation} />
            {((!offers.length && !conversationNeedsInput && hasOperationalRequest) || recoveryActive) && (
              <CurrentDecision request={request} offers={offers} busy={busy} initializing={initializing} />
            )}
            {((!offers.length && !conversationNeedsInput && hasOperationalRequest) || recoveryActive || request?.projection?.selection_intent?.station_id) && (
              <VerifiedDecisionRail
                snapshot={data}
                request={request}
                offers={offers}
                operation={operation}
                pendingStationId={pendingChoice}
              />
            )}
            <ActionProposalArtifact
              request={request}
              offers={offers}
              hiddenDuringMutation={["fault", "reset"].includes(operation)}
            />
            <ChargingLifecycle
              request={request}
              charging={activeCharging}
              onAction={runChargingAction}
              busy={interactionDisabled}
            />
          </div>}

        </div>
        <RecommendationOverlay
          request={durableRequest || request}
          offers={offers}
          locationResult={locationResult}
          busy={interactionDisabled}
          selectedStationId={request?.accepted_station_id || request?.projection?.selection_intent?.station_id}
          selectedMapStationId={selectedMapStationId}
          onFocusStation={setSelectedMapStationId}
          onWhy={explainOffer}
          onAccept={acceptOffer}
          recovery={recoveryActive}
        />
        <DemoControls
          mode={data?.mode}
          hasRequest={Boolean(request)}
          hasActiveSession={Boolean(activeCharging?.session)}
          disabled={interactionDisabled}
          onFault={() => runDemoAction("fault")}
          onReset={() => runDemoAction("reset")}
        />
      </div>
    </Shell>
  );
}

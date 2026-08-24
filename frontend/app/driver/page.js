"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Shell } from "../../components/Shell";
import {
  ConversationPanel,
  CurrentDecision,
  StructuredRequestDisclosure,
} from "../../components/driver/DriverCore";
import { VehicleLocationSetup } from "../../components/driver/DriverIntegration";
import { RecommendationOverlay } from "../../components/driver/RecommendationOverlay";
import { DriverJourney } from "../../components/driver/DriverJourney";
import styles from "../../components/driver/DriverCore.module.css";
import {
  createDurableDriverRequest,
  createDriverReservation,
  checkInDriverReservation,
  cancelDriverReservation,
  continueDurableConversation,
  driverSessionApi,
  explainDurableOffer,
  listDurableDriverRequests,
  getDriverRuntimeState,
  markDriverNotificationRead,
  observeDriverChargingSession,
  setDurableDriverLocation,
  startDriverChargingSession,
  waitForDurableOptimization,
} from "../../lib/driver-session";
import {
  buildStructuredUtterance,
  isWhyUtterance,
  stationName,
} from "../../lib/driver-view-model.mjs";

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
  const [locationResult, setLocationResult] = useState(null);
  const [selectedMapStationId, setSelectedMapStationId] = useState(null);
  const [activeRequestId, setActiveRequestId] = useState(null);
  const [durableRequest, setDurableRequest] = useState(null);
  const [requestHistory, setRequestHistory] = useState([]);
  const [setupExpanded, setSetupExpanded] = useState(true);
  const [reservation, setReservation] = useState(null);
  const [chargingSession, setChargingSession] = useState(null);
  const [notifications, setNotifications] = useState([]);
  const messageSequence = useRef(0);
  const requestSequence = useRef(0);

  const appendMessage = useCallback((role, text, kind = "response", evidence = false) => {
    messageSequence.current += 1;
    setMessages((current) => [
      ...current,
      { id: `${role}-${messageSequence.current}`, role, text, kind, evidence },
    ]);
  }, []);

  const refresh = useCallback(async () => {
    const sequence = ++requestSequence.current;
    setInitializing(true);
    setError("");
    try {
      const [requestHistory, runtime] = await Promise.all([
        listDurableDriverRequests(),
        getDriverRuntimeState(),
      ]);
      if (sequence !== requestSequence.current) return;
      const latestDurable = requestHistory.at(-1) || null;
      const persistedOffers = latestDurable?.projection?.offers || [];
      const persistedLocation = latestDurable?.projection?.location_result || null;
      setRequestHistory(requestHistory);
      setReservation(runtime.reservation);
      setChargingSession(runtime.chargingSession);
      setNotifications(runtime.notifications);
      const currentRequest = latestDurable;
      setActiveRequestId(currentRequest?.request_id || null);
      setDurableRequest(latestDurable);
      setData({
        request: currentRequest,
        offers: persistedOffers,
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
    if (!reservation?.reservation_id && !chargingSession?.charging_session_id) return undefined;
    let cancelled = false;
    const syncRuntime = async () => {
      try {
        const runtime = await getDriverRuntimeState();
        if (cancelled) return;
        setReservation(runtime.reservation);
        setChargingSession(runtime.chargingSession);
        setNotifications(runtime.notifications);
      } catch {
        // Manual refresh owns user-facing transport errors.
      }
    };
    const timer = globalThis.setInterval(syncRuntime, 5_000);
    return () => { cancelled = true; globalThis.clearInterval(timer); };
  }, [reservation?.reservation_id, chargingSession?.charging_session_id]);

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
    setBusy(true);
    setOperation("acceptance");
    setError("");
    setLastAttempt(null);
    try {
      const requestId = request?.request_id || activeRequestId;
      if (!requestId) throw new Error("Chưa có yêu cầu sạc hiện hành để chọn trạm.");
      if (durableRequest?.request_id !== requestId) throw new Error("Yêu cầu hiện tại chưa được đồng bộ.");
      await driverSessionApi(`/api/product/v2/driver/requests/${requestId}/selection`, {
        method: "POST",
        headers: { "Idempotency-Key": `selection-${requestId}-${stationId}-${durableRequest.version}` },
        body: JSON.stringify({ station_id: stationId, expected_version: durableRequest.version }),
      });
      if (sequence !== requestSequence.current) return;
      const revalidated = await waitForDurableOptimization(requestId);
      const selectedOffer = (revalidated.projection?.offers || []).find(
        (offer) => offer.station_id === stationId && offer.status === "VERIFIED_FEASIBLE",
      );
      if (!selectedOffer?.offer_id) throw new Error("Phương án vừa chọn chưa vượt qua bước kiểm tra giữ chỗ.");
      const reserved = await createDriverReservation(requestId, selectedOffer.offer_id, revalidated.version);
      const persistedSelection = await driverSessionApi(`/api/product/v2/driver/requests/${requestId}`);
      const persistedOffers = persistedSelection.projection?.offers || [];
      setReservation(reserved.reservation);
      setDurableRequest(persistedSelection);
      setRequestHistory((current) => current.map((item) => (
        item.request_id === persistedSelection.request_id ? persistedSelection : item
      )));
      setData({ request: persistedSelection, offers: persistedOffers });
      appendMessage("agent", `Đã giữ chỗ tại ${stationName(stationId)}. Bạn cần check-in trước thời hạn hiển thị để chỗ sạc không được giải phóng.`, "acceptance");
    } catch (requestError) {
      if (sequence !== requestSequence.current) return;
      setData((previous) => clearedBusinessState(previous));
      setError(`${requestError instanceof Error ? requestError.message : "Không thể gửi lựa chọn để kiểm tra."} Hãy tải lại trạng thái hiện tại; hệ thống sẽ không tự gửi lại lựa chọn của bạn.`);
      setLastAttempt({ type: "refresh" });
    } finally {
      if (sequence === requestSequence.current) {
        setBusy(false);
        setOperation(null);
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

  async function handleCheckIn() {
    if (!reservation || busy) return;
    setBusy(true);
    try {
      const result = await checkInDriverReservation(reservation.reservation_id, reservation.version);
      setReservation(result.reservation);
      appendMessage("agent", "Đã xác nhận bạn có mặt tại trạm. Phiên sạc có thể được bắt đầu.", "response");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Không thể check-in.");
    } finally { setBusy(false); }
  }

  async function handleCancelReservation() {
    if (!reservation || busy) return;
    setBusy(true);
    try {
      await cancelDriverReservation(reservation.reservation_id, reservation.version);
      setReservation(null);
      appendMessage("agent", "Đã hủy giữ chỗ. Trạm được giải phóng và yêu cầu sẽ được đánh giá lại khi cần.", "response");
      const runtime = await getDriverRuntimeState();
      setNotifications(runtime.notifications);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Không thể hủy giữ chỗ.");
    } finally { setBusy(false); }
  }

  async function handleStartCharging() {
    if (!reservation || busy) return;
    setBusy(true);
    try {
      const result = await startDriverChargingSession(reservation.reservation_id);
      setChargingSession(result.charging_session);
      setReservation(null);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Không thể bắt đầu phiên sạc.");
    } finally { setBusy(false); }
  }

  async function handleSimulate(action) {
    if (!chargingSession || busy) return;
    setBusy(true);
    try {
      let status = action;
      let delivered = Number(chargingSession.delivered_energy_kwh || 0);
      let power = 30;
      if (action === "CONNECTED") power = null;
      if (action === "PROGRESS") {
        status = "CHARGING";
        delivered = Math.min(Number(chargingSession.required_energy_kwh), delivered + Number(chargingSession.required_energy_kwh) * .25);
      }
      if (action === "COMPLETE") {
        status = "CHARGING";
        delivered = Number(chargingSession.required_energy_kwh);
        power = 0;
      }
      const result = await observeDriverChargingSession(chargingSession, status, delivered, power);
      setChargingSession(result.charging_session);
      const runtime = await getDriverRuntimeState();
      setNotifications(runtime.notifications);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Không thể cập nhật mô phỏng.");
    } finally { setBusy(false); }
  }

  async function handleReadNotification(notificationId) {
    await markDriverNotificationRead(notificationId);
    setNotifications((current) => current.map((item) => (
      item.notification_id === notificationId ? { ...item, status: "READ" } : item
    )));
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
  const hasDecisionContent = hasOperationalRequest && !offers.length;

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

        <DriverJourney
          reservation={reservation}
          chargingSession={chargingSession}
          notifications={notifications}
          busy={interactionDisabled}
          onCheckIn={handleCheckIn}
          onCancel={handleCancelReservation}
          onStartCharging={handleStartCharging}
          onSimulate={handleSimulate}
          onReadNotification={handleReadNotification}
        />

        <div className={`${styles.driverLayout} ${offers.length ? styles.resultReadyLayout : ""} ${!hasDecisionContent ? styles.draftLayout : ""}`}>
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
                conversationDraft={conversationDraft}
              />
            )}
            {offers.length ? <details className={styles.conversationDisclosure}><summary>Trao đổi thêm với P-036</summary>{conversationPanel}</details> : conversationPanel}
          </div>

          {hasDecisionContent && <div className={styles.decisionArea}>
            {!conversationNeedsInput && (
              <CurrentDecision request={request} offers={offers} busy={busy} initializing={initializing} />
            )}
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
          recovery={durableRequest?.status === "SELECTION_REQUIRES_REVIEW"}
        />
      </div>
    </Shell>
  );
}

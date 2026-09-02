"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/providers/AuthProvider";
import { ApprovalCard } from "@/components/chat/ApprovalCard";
import { ChargingRequestForm } from "@/components/ChargingRequestForm";
import { useChatStream } from "@/features/chat/useChatStream";
import { useSpeechToText } from "@/features/chat/useSpeechToText";
import { api } from "@/lib/api/domain";
import { chargingRequestFormEnabled } from "@/lib/feature-flags";
import { formatDateTime } from "@/lib/format";
import { NavIcon } from "@/components/Icons";
import { MissingInfoCard } from "@/components/chat/MissingInfoCard";
import { RichMessage } from "@/components/chat/RichMessage";
import { getChatMapActionLabel } from "@/lib/chat-map";

const suggestions = [
  "Tìm trạm sạc trong bán kính 2km",
  "Sạc lên 90% trước 7 giờ sáng mai",
  "Cho tôi xem lịch sạc hiện tại",
];

export function ChatWidget({ open, conversationId, onClose, keyboardOpen = false }) {
  const router = useRouter();
  const { user } = useAuth();
  const [input, setInput] = useState("");
  const [conversations, setConversations] = useState([]);
  const [showHistory, setShowHistory] = useState(false);
  const [requestFormOpen, setRequestFormOpen] = useState(false);
  const messagesRef = useRef(null);
  const textareaRef = useRef(null);
  const requestFormTriggerRef = useRef(null);
  const refresh = useCallback(() => api.conversations().then(setConversations).catch(() => {}), []);
  const chat = useChatStream({
    onCompleted: (data) => {
      refresh();
      window.dispatchEvent(new Event("smartcharging:notifications-refresh"));
      if (data.verified_offers?.length) {
        const selection = {
          stationIds: data.station_ids || data.verified_offers.map((item) => item.station_id),
          focusId: data.station_focus_id || null,
          presentation: data.map_presentation || "recommendations",
          verifiedOffers: data.verified_offers,
          conversationId: data.conversation_id || chat.conversationId,
        };
        if (selection.presentation === "recommendations") {
          localStorage.setItem("smartcharging:agent-stations", JSON.stringify(selection));
        } else {
          localStorage.removeItem("smartcharging:agent-stations");
        }
        window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", { detail: selection }));
        if (selection.presentation === "directions") {
          onClose();
          router.push("/dashboard");
        }
      } else if (data.station_ids?.length) {
        // A resolved station should update the map immediately, while the chat
        // remains open so the user can continue reading or asking follow-ups.
        highlightStations(data.station_ids, data.station_focus_id, false, [], data.map_presentation);
      } else {
        highlightStations([], null, false, [], null);
      }
    },
  });

  const selectConversation = chat.selectConversation;
  const setCurrentLocation = chat.setCurrentLocation;
  const setMaxSearchRadiusKm = chat.setMaxSearchRadiusKm;
  const setPreferredStationId = chat.setPreferredStationId;
  const setSelectedVehicleId = chat.setSelectedVehicleId;
  const setLocationPermissionDenied = chat.setLocationPermissionDenied;
  const sendChatMessage = chat.send;
  useEffect(() => {
    if (!open) return;
    refresh();
    if (conversationId && conversationId !== chat.conversationId) selectConversation(conversationId).catch(() => {});
  }, [chat.conversationId, conversationId, open, refresh, selectConversation]);

  useEffect(() => {
    setPreferredStationId(user?.preferred_station_id || "");
    setMaxSearchRadiusKm(Math.min(10, Number(user?.max_search_radius_km || 10)));
    setSelectedVehicleId(localStorage.getItem("smartcharging:selected-vehicle") || "");
    let cancelled = false;

    async function syncLocationPermission() {
      try {
        const stored = JSON.parse(localStorage.getItem("smartcharging:last-location") || "null");
        let permissionState = null;
        if (navigator.permissions?.query) {
          permissionState = (await navigator.permissions.query({ name: "geolocation" })).state;
        }
        if (cancelled) return;
        const denied = permissionState
          ? permissionState === "denied"
          : localStorage.getItem("smartcharging:location-denied") === "1";
        if (denied) {
          localStorage.removeItem("smartcharging:last-location");
          localStorage.setItem("smartcharging:location-denied", "1");
          setCurrentLocation(null);
          setLocationPermissionDenied(true);
          return;
        }
        if (stored?.latitude != null && stored?.longitude != null) {
          setCurrentLocation(stored);
        }
        setLocationPermissionDenied(false);
      } catch {
        const stored = JSON.parse(localStorage.getItem("smartcharging:last-location") || "null");
        if (stored?.latitude != null && stored?.longitude != null) {
          setCurrentLocation(stored);
        }
        setLocationPermissionDenied(
          localStorage.getItem("smartcharging:location-denied") === "1",
        );
      }
    }

    syncLocationPermission();
    return () => { cancelled = true; };
  }, [setCurrentLocation, setLocationPermissionDenied, setMaxSearchRadiusKm, setPreferredStationId, setSelectedVehicleId, user?.max_search_radius_km, user?.preferred_station_id]);

  useEffect(() => {
    const update = (event) => {
      setCurrentLocation(event.detail);
      setLocationPermissionDenied(false);
    };
    window.addEventListener("smartcharging:location-updated", update);
    return () => window.removeEventListener("smartcharging:location-updated", update);
  }, [setCurrentLocation, setLocationPermissionDenied]);

  useEffect(() => {
    const denied = () => {
      setCurrentLocation(null);
      setLocationPermissionDenied(true);
    };
    window.addEventListener("smartcharging:location-denied", denied);
    return () => window.removeEventListener("smartcharging:location-denied", denied);
  }, [setCurrentLocation, setLocationPermissionDenied]);

  useEffect(() => {
    const update = (event) => setSelectedVehicleId(event.detail?.vehicleId || "");
    window.addEventListener("smartcharging:vehicle-selected", update);
    return () => window.removeEventListener("smartcharging:vehicle-selected", update);
  }, [setSelectedVehicleId]);

  useEffect(() => {
    const confirmed = () => {
      refresh();
      if (chat.conversationId) selectConversation(chat.conversationId).catch(() => {});
    };
    window.addEventListener("smartcharging:station-confirmed", confirmed);
    return () => window.removeEventListener("smartcharging:station-confirmed", confirmed);
  }, [chat.conversationId, refresh, selectConversation]);

  useEffect(() => {
    const messages = messagesRef.current;
    if (messages) messages.scrollTo({ top: messages.scrollHeight, behavior: "smooth" });
  }, [chat.messages, chat.progress]);

  const sendVoiceTranscript = useCallback(async (text) => {
    setInput("");
    await sendChatMessage(text);
  }, [sendChatMessage]);
  const speech = useSpeechToText({
    onPartial: setInput,
    onResult: sendVoiceTranscript,
    paused: chat.isStreaming || !open,
    active: open,
  });

  function submit(event) {
    event.preventDefault();
    const value = input;
    setInput("");
    chat.send(value);
  }

  function highlightStations(stationIds, focusId = null, navigate = false, verifiedOffers = [], presentation = "recommendations") {
    const selection = {
      stationIds,
      focusId,
      verifiedOffers,
      presentation,
      conversationId: chat.conversationId,
    };
    if (presentation === "recommendations") {
      localStorage.setItem("smartcharging:agent-stations", JSON.stringify(selection));
    } else {
      localStorage.removeItem("smartcharging:agent-stations");
    }
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", { detail: selection }));
    if (navigate) {
      onClose();
      router.push("/dashboard");
    }
  }

  function closeChat() {
    textareaRef.current?.blur();
    setPreferredStationId(user?.preferred_station_id || "");
    localStorage.removeItem("smartcharging:agent-stations");
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", {
      detail: { stationIds: [], focusId: null },
    }));
    onClose();
  }

  function startNewConversation() {
    chat.selectConversation(null);
    setShowHistory(false);
    localStorage.removeItem("smartcharging:agent-stations");
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", {
      detail: { stationIds: [], focusId: null, presentation: null },
    }));
  }

  function showFormRecommendation({ request, recommendation }) {
    const offers = recommendation.offers || [];
    const selection = {
      stationIds: offers.map((item) => item.station_id),
      focusId: offers[0]?.station_id || null,
      presentation: "recommendations",
      verifiedOffers: offers,
      conversationId: null,
      requestId: request.id,
    };
    localStorage.setItem("smartcharging:agent-stations", JSON.stringify(selection));
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", { detail: selection }));
    setRequestFormOpen(false);
    onClose();
    router.push("/dashboard");
  }

  if (!open) return null;
  return (
    <>
    <section
      className={`chat-widget${chargingRequestFormEnabled ? " has-plan-action" : ""}`}
      data-keyboard-open={keyboardOpen ? "true" : "false"}
      aria-label="Trợ lý sạc SmartCharging"
    >
      <header className="chat-widget-header">
        <div className="assistant-identity"><span className="assistant-avatar"><NavIcon name="chat" /></span><span><strong>Trợ lý SmartCharging</strong><small>Sẵn sàng hỗ trợ</small></span></div>
        <div className="chat-header-actions">
          <button className="icon-button" type="button" onClick={() => setShowHistory((value) => !value)} title="Lịch sử hội thoại"><NavIcon name="list" /></button>
          <button className="icon-button" type="button" onClick={closeChat} title="Thu nhỏ"><NavIcon name="close" /></button>
        </div>
      </header>

      {showHistory && (
        <aside className="chat-history-popover">
          <button type="button" className="conversation-item" onClick={startNewConversation}><strong>+ Hội thoại mới</strong></button>
          {conversations.map((item) => <button type="button" key={item.id} className={`conversation-item${chat.conversationId === item.id ? " active" : ""}`} onClick={() => { chat.selectConversation(item.id); setShowHistory(false); }}><strong>{item.title || "Cuộc trò chuyện"}</strong><small>{formatDateTime(item.updated_at)}</small></button>)}
        </aside>
      )}

      {chargingRequestFormEnabled && <div className="chat-plan-action-bar"><button ref={requestFormTriggerRef} type="button" onClick={() => setRequestFormOpen(true)}><NavIcon name="calendar" /><span><strong>Lập kế hoạch sạc</strong><small>Nhập nhanh xe, mức pin và thời gian</small></span><NavIcon name="chevron-right" /></button></div>}

      <div className="chat-widget-messages" ref={messagesRef}>
        {!chat.messages.length && <div className="chat-widget-welcome"><h2>Xin chào, mình có thể giúp gì?</h2><p>Hãy mô tả xe, mức pin và thời điểm bạn cần sử dụng.</p><div className="widget-suggestions">{suggestions.map((text) => <button type="button" key={text} onClick={() => chat.send(text)}>{text}</button>)}</div></div>}
        {chat.messages.map((message) => {
          const mapActionLabel = getChatMapActionLabel(message);
          return <article key={message.id} className={`message message-${message.role} ${message.status || ""}`}><span className="message-role">{message.role === "user" ? "Bạn" : "SmartCharging"}</span>{message.missingFields?.length > 0 ? <MissingInfoCard leadingText={message.content} fields={message.missingFields} /> : message.content ? <RichMessage content={message.content} /> : <span className="typing"><i /><i /><i /></span>}{mapActionLabel && <button className="map-proposal-button" type="button" onClick={() => highlightStations(message.stationIds, message.stationFocusId, true, message.verifiedOffers || [], message.mapPresentation)}>{mapActionLabel}</button>}{message.status === "failed" && <small className="message-error">Phản hồi chưa hoàn tất</small>}</article>;
        })}
        {chat.progress && <div className="progress-line"><span className="spinner" />{chat.progress}</div>}
        <ApprovalCard approval={chat.pendingApproval} onDecision={chat.decide} busy={chat.isStreaming} />
        {chat.streamError && <div className="alert alert-error">{chat.streamError}</div>}
        <div />
      </div>

      <form className={`chat-widget-composer${speech.supported ? " has-mic" : ""}`} onSubmit={submit}>
        <textarea ref={textareaRef} rows="1" value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form.requestSubmit(); } }} placeholder={speech.listening ? "Đang nghe…" : "Nhập yêu cầu sạc…"} disabled={chat.isStreaming} />
        {/* Ẩn hẳn nút khi trình duyệt không hỗ trợ, thay vì hiện một nút bấm không có tác dụng. */}
        {speech.supported && (
          <button
            type="button"
            className={`mic-button${speech.enabled ? " is-listening" : ""}${speech.connecting || speech.submitting ? " is-working" : ""}`}
            onClick={speech.toggle}
            disabled={speech.connecting}
            aria-pressed={speech.enabled}
            aria-label={speech.enabled ? "Tắt chế độ giọng nói" : "Bật chế độ giọng nói"}
            title={speech.enabled ? "Tắt chế độ giọng nói" : "Bật chế độ giọng nói liên tục"}
          >
            <NavIcon name="mic" />
          </button>
        )}
        <button className="send-button" disabled={!input.trim() || chat.isStreaming} aria-label="Gửi tin nhắn">↑</button>
        {/* aria-live để trình đọc màn hình theo được trạng thái ghi âm và lỗi. */}
        {(speech.enabled || speech.connecting || speech.error) && (
          <p className={`mic-status${speech.error ? " is-error" : ""}`} role="status" aria-live="polite">
            {speech.error
              || (speech.connecting
                ? "Đang kết nối nhận dạng giọng nói realtime…"
                : chat.isStreaming || speech.submitting
                  ? "Voice đang tạm dừng trong khi Agent trả lời."
                  : "Voice đang bật — hệ thống tự gửi sau 1 giây im lặng.")}
          </p>
        )}
      </form>
    </section>
    {chargingRequestFormEnabled && <ChargingRequestForm open={requestFormOpen} onClose={() => setRequestFormOpen(false)} onRecommended={showFormRecommendation} triggerRef={requestFormTriggerRef} />}
    </>
  );
}

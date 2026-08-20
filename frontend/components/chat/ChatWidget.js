"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/providers/AuthProvider";
import { ApprovalCard } from "@/components/chat/ApprovalCard";
import { useChatStream } from "@/features/chat/useChatStream";
import { api } from "@/lib/api/domain";
import { formatDateTime } from "@/lib/format";
import { NavIcon } from "@/components/Icons";

const suggestions = [
  "Tìm trạm phù hợp để sạc xe",
  "Sạc lên 90% trước 7 giờ sáng mai",
  "Cho tôi xem lịch sạc hiện tại",
];

export function ChatWidget({ open, conversationId, onClose }) {
  const router = useRouter();
  const { user } = useAuth();
  const [input, setInput] = useState("");
  const [conversations, setConversations] = useState([]);
  const [showHistory, setShowHistory] = useState(false);
  const [cancelledScheduleIds, setCancelledScheduleIds] = useState([]);
  const [cancellingScheduleId, setCancellingScheduleId] = useState(null);
  const [proposalError, setProposalError] = useState("");
  const [scheduleById, setScheduleById] = useState({});
  const lastStationFocusRef = useRef(null);
  const bottomRef = useRef(null);
  const refresh = useCallback(() => api.conversations().then(setConversations).catch(() => {}), []);
  const refreshSchedules = useCallback(async () => {
    const items = await api.mySchedules().catch(() => []);
    setScheduleById(Object.fromEntries(items.map((item) => [item.id, item])));
    return items;
  }, []);
  const chat = useChatStream({
    onCompleted: async (data) => {
      refresh();
      window.dispatchEvent(new Event("smartcharging:notifications-refresh"));
      let openedMapResult = false;
      if (data.charging_schedule_id) {
        const schedules = await refreshSchedules();
        const schedule = schedules.find((item) => item.id === data.charging_schedule_id);
        if (schedule?.status === "proposed" && new Date(schedule.planned_end_time) > new Date()) {
          localStorage.setItem("smartcharging:selected-schedule", JSON.stringify(schedule));
          localStorage.removeItem("smartcharging:agent-stations");
          window.dispatchEvent(new CustomEvent("smartcharging:schedule-selected", { detail: { schedule } }));
          openedMapResult = true;
        }
      } else if (data.station_ids?.length) {
        lastStationFocusRef.current = data.station_focus_id || null;
        if (data.station_focus_id) setPreferredStationId(data.station_focus_id);
        highlightStations(data.station_ids, data.station_focus_id);
        openedMapResult = true;
      }
      if (openedMapResult) {
        onClose();
        router.push("/dashboard");
      }
    },
  });

  const selectConversation = chat.selectConversation;
  const setCurrentLocation = chat.setCurrentLocation;
  const setMaxSearchRadiusKm = chat.setMaxSearchRadiusKm;
  const setPreferredStationId = chat.setPreferredStationId;
  useEffect(() => {
    if (!open) return;
    refresh();
    refreshSchedules();
    if (conversationId && conversationId !== chat.conversationId) selectConversation(conversationId).catch(() => {});
  }, [chat.conversationId, conversationId, open, refresh, refreshSchedules, selectConversation]);

  useEffect(() => {
    setPreferredStationId(user?.preferred_station_id || "");
    setMaxSearchRadiusKm(Math.min(10, Number(user?.max_search_radius_km || 10)));
    try {
      const stored = JSON.parse(localStorage.getItem("smartcharging:last-location") || "null");
      if (stored?.latitude != null && stored?.longitude != null) setCurrentLocation(stored);
    } catch {
      // Ignore malformed client-side location cache.
    }
  }, [setCurrentLocation, setMaxSearchRadiusKm, setPreferredStationId, user?.max_search_radius_km, user?.preferred_station_id]);

  useEffect(() => {
    const update = (event) => setCurrentLocation(event.detail);
    window.addEventListener("smartcharging:location-updated", update);
    return () => window.removeEventListener("smartcharging:location-updated", update);
  }, [setCurrentLocation]);

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [chat.messages, chat.progress]);

  function submit(event) {
    event.preventDefault();
    const value = input;
    setInput("");
    chat.send(value);
  }

  async function showOnMap(scheduleId) {
    try {
      const schedules = await refreshSchedules();
      const schedule = schedules.find((item) => item.id === scheduleId);
      if (schedule?.status === "proposed" && new Date(schedule.planned_end_time) > new Date()) {
        localStorage.setItem("smartcharging:selected-schedule", JSON.stringify(schedule));
        window.dispatchEvent(new CustomEvent("smartcharging:schedule-selected", { detail: { schedule } }));
      } else {
        throw new Error("Đề xuất này đã được xác nhận hoặc đã quá hạn.");
      }
      setProposalError("");
      onClose();
      router.push(`/dashboard?proposal=${encodeURIComponent(scheduleId)}`);
    } catch (actionError) {
      setProposalError(actionError.message || "Không thể mở đề xuất này.");
    }
  }

  async function cancelProposal(scheduleId) {
    setCancellingScheduleId(scheduleId);
    setProposalError("");
    try {
      const schedules = await api.mySchedules();
      const schedule = schedules.find((item) => item.id === scheduleId);
      if (!schedule?.request_id) throw new Error("Không tìm thấy đề xuất cần hủy.");
      await api.cancelRequest(schedule.request_id);
      setCancelledScheduleIds((current) => [...current, scheduleId]);
      setScheduleById((current) => ({
        ...current,
        [scheduleId]: { ...current[scheduleId], status: "cancelled" },
      }));
      localStorage.removeItem("smartcharging:selected-schedule");
      window.dispatchEvent(new CustomEvent("smartcharging:schedule-selected", { detail: { schedule: null } }));
      window.dispatchEvent(new Event("smartcharging:notifications-refresh"));
    } catch (actionError) {
      setProposalError(actionError.message || "Không thể hủy đề xuất.");
    } finally {
      setCancellingScheduleId(null);
    }
  }

  function highlightStations(stationIds, focusId = null, navigate = false) {
    const selection = { stationIds, focusId };
    localStorage.removeItem("smartcharging:selected-schedule");
    localStorage.setItem("smartcharging:agent-stations", JSON.stringify(selection));
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", { detail: selection }));
    if (navigate) router.push("/dashboard");
  }

  function closeChat() {
    lastStationFocusRef.current = null;
    setPreferredStationId(user?.preferred_station_id || "");
    localStorage.removeItem("smartcharging:agent-stations");
    window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", {
      detail: { stationIds: [], focusId: null },
    }));
    onClose();
  }

  function isActionableProposal(scheduleId) {
    const schedule = scheduleById[scheduleId];
    return schedule?.status === "proposed"
      && new Date(schedule.planned_end_time) > new Date();
  }

  if (!open) return null;
  return (
    <section className="chat-widget" aria-label="Trợ lý sạc SmartCharging">
      <header className="chat-widget-header">
        <div className="assistant-identity"><span className="assistant-avatar"><NavIcon name="chat" /></span><span><strong>Trợ lý SmartCharging</strong><small>Sẵn sàng hỗ trợ</small></span></div>
        <div className="chat-header-actions">
          <button className="icon-button" type="button" onClick={() => setShowHistory((value) => !value)} title="Lịch sử hội thoại"><NavIcon name="list" /></button>
          <button className="icon-button" type="button" onClick={closeChat} title="Thu nhỏ"><NavIcon name="close" /></button>
        </div>
      </header>

      {showHistory && (
        <aside className="chat-history-popover">
          <button type="button" className="conversation-item" onClick={() => { chat.selectConversation(null); setShowHistory(false); }}><strong>+ Hội thoại mới</strong></button>
          {conversations.map((item) => <button type="button" key={item.id} className={`conversation-item${chat.conversationId === item.id ? " active" : ""}`} onClick={() => { chat.selectConversation(item.id); setShowHistory(false); }}><strong>{item.title || "Cuộc trò chuyện"}</strong><small>{formatDateTime(item.updated_at)}</small></button>)}
        </aside>
      )}

      <div className="chat-widget-messages">
        {!chat.messages.length && <div className="chat-widget-welcome"><h2>Xin chào, mình có thể giúp gì?</h2><p>Hãy mô tả xe, mức pin và thời điểm bạn cần sử dụng.</p><div className="widget-suggestions">{suggestions.map((text) => <button type="button" key={text} onClick={() => chat.send(text)}>{text}</button>)}</div></div>}
        {chat.messages.map((message) => <article key={message.id} className={`message message-${message.role} ${message.status || ""}`}><span className="message-role">{message.role === "user" ? "Bạn" : "SmartCharging"}</span><div>{message.content || <span className="typing"><i /><i /><i /></span>}</div>{message.chargingScheduleId && isActionableProposal(message.chargingScheduleId) && !cancelledScheduleIds.includes(message.chargingScheduleId) && <div className="proposal-chat-actions"><button className="map-proposal-button" type="button" onClick={() => showOnMap(message.chargingScheduleId)}>Xem đề xuất trên bản đồ</button><button className="map-proposal-button danger" type="button" disabled={cancellingScheduleId === message.chargingScheduleId} onClick={() => cancelProposal(message.chargingScheduleId)}>{cancellingScheduleId === message.chargingScheduleId ? "Đang hủy…" : "Hủy đề xuất"}</button></div>}{message.chargingScheduleId && cancelledScheduleIds.includes(message.chargingScheduleId) && <small className="message-success">Đề xuất đã được hủy.</small>}{message.stationIds?.length > 0 && !message.chargingScheduleId && <button className="map-proposal-button" type="button" onClick={() => highlightStations(message.stationIds, message.stationFocusId, true)}>Xem trạm trên bản đồ</button>}{message.status === "failed" && <small className="message-error">Phản hồi chưa hoàn tất</small>}</article>)}
        {chat.progress && <div className="progress-line"><span className="spinner" />{chat.progress}</div>}
        <ApprovalCard approval={chat.pendingApproval} onDecision={chat.decide} busy={chat.isStreaming} />
        {proposalError && <div className="alert alert-error">{proposalError}</div>}
        {chat.streamError && <div className="alert alert-error">{chat.streamError}</div>}
        <div ref={bottomRef} />
      </div>

      <form className="chat-widget-composer" onSubmit={submit}>
        <textarea rows="1" value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form.requestSubmit(); } }} placeholder="Nhập yêu cầu sạc…" disabled={chat.isStreaming} />
        <button className="send-button" disabled={!input.trim() || chat.isStreaming} aria-label="Gửi tin nhắn">↑</button>
      </form>
    </section>
  );
}

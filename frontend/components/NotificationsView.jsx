"use client";

import React, { useCallback, useEffect, useState } from "react";
import { LoadingBlock } from "@/components/AsyncState";
import { api } from "@/lib/api/domain";
import { formatDateTime } from "@/lib/format";
import { deduplicateNotifications } from "@/lib/notifications";

export function NotificationsView({ onOpenChat, compact = false }) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setItems(deduplicateNotifications(await api.notifications()));
      setError("");
    } catch (requestError) {
      setError(requestError.message);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function read(id) {
    await api.markNotificationRead(id);
    window.dispatchEvent(new Event("smartcharging:notifications-refresh"));
    await load();
  }

  async function open(notification) {
    if (!notification.is_read) await api.markNotificationRead(notification.id);
    const conversationId = notification.payload?.conversation_id;
    if (notification.notification_type === "approval_required" && conversationId) {
      window.dispatchEvent(new Event("smartcharging:notifications-refresh"));
      if (onOpenChat) onOpenChat(conversationId);
      else window.dispatchEvent(new CustomEvent("smartcharging:open-chat", { detail: { conversationId } }));
      return;
    }
    await load();
  }

  async function readAll() {
    await api.markAllNotificationsRead();
    window.dispatchEvent(new Event("smartcharging:notifications-refresh"));
    await load();
  }

  return <div className={`notifications-view${compact ? " notifications-view-compact" : ""}`}>
    <header className="page-header notifications-heading">
      <div><span className="overline">INBOX</span><h1>Thông báo</h1><p>Kết quả lập lịch, phê duyệt và thay đổi phiên sạc.</p></div>
      <button className="button button-secondary" onClick={readAll}>Đánh dấu tất cả đã đọc</button>
    </header>
    {error && <div className="alert alert-error">{error}</div>}
    {!items ? <LoadingBlock /> : <section className="card notifications-card">
      <div className="data-list">{items.map((notification) => <div className="data-row" key={notification.id}>
        <span><strong>{notification.title}</strong><small>{notification.content}</small></span>
        <span>{formatDateTime(notification.created_at)}</span>
        <span>{notification.is_read ? "Đã đọc" : "Chưa đọc"}</span>
        <span>{notification.notification_type === "approval_required" && notification.payload?.conversation_id
          ? <button className="button button-primary" onClick={() => open(notification)}>Mở trong chat</button>
          : !notification.is_read && <button className="button button-quiet" onClick={() => read(notification.id)}>Đánh dấu đã đọc</button>}
        </span>
      </div>)}</div>
      {!items.length && <div className="empty-state">Chưa có thông báo.</div>}
    </section>}
  </div>;
}

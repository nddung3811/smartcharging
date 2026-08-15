"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api/domain";

export function NotificationCenter({ onUnreadChange, onOpenChat }) {
  const router = useRouter();
  const [toast, setToast] = useState(null);
  const knownIds = useRef(new Set());
  const initialized = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const items = await api.notifications();
      onUnreadChange(items.filter((item) => !item.is_read).length);
      const fresh = items.find((item) => !item.is_read && !knownIds.current.has(item.id));
      items.forEach((item) => knownIds.current.add(item.id));
      if (fresh && initialized.current) setToast(fresh);
      if (!initialized.current) {
        initialized.current = true;
        if (fresh) setToast(fresh);
      }
    } catch {
      // Polling notifications must not interrupt the active page.
    }
  }, [onUnreadChange]);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 10000);
    const handler = () => refresh();
    window.addEventListener("smartcharging:notifications-refresh", handler);
    return () => { clearInterval(timer); window.removeEventListener("smartcharging:notifications-refresh", handler); };
  }, [refresh]);

  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(() => setToast(null), 5500);
    return () => clearTimeout(timer);
  }, [toast]);

  async function openToast() {
    if (!toast) return;
    if (!toast.is_read) await api.markNotificationRead(toast.id).catch(() => {});
    const conversationId = toast.payload?.conversation_id;
    if (toast.notification_type === "approval_required" && conversationId) onOpenChat(conversationId);
    else router.push("/notifications");
    setToast(null);
    refresh();
  }

  if (!toast) return null;
  return (
    <button className="notification-toast" type="button" onClick={openToast}>
      <span className="toast-icon">!</span>
      <span><strong>{toast.title}</strong><small>{toast.content}</small></span>
      <span className="toast-close" onClick={(event) => { event.stopPropagation(); setToast(null); }}>×</span>
    </button>
  );
}

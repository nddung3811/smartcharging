"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api/domain";
import { deduplicateNotifications } from "@/lib/notifications";

export function NotificationCenter({ onUnreadChange, onOpenChat }) {
  const router = useRouter();
  const [toast, setToast] = useState(null);
  const knownIds = useRef(new Set());
  const refreshRunning = useRef(false);

  useEffect(() => {
    try {
      knownIds.current = new Set(JSON.parse(sessionStorage.getItem("smartcharging:notification-popups") || "[]"));
    } catch {
      knownIds.current = new Set();
    }
  }, []);

  const rememberToast = useCallback((id) => {
    knownIds.current.add(id);
    sessionStorage.setItem(
      "smartcharging:notification-popups",
      JSON.stringify([...knownIds.current]),
    );
  }, []);

  const refresh = useCallback(async () => {
    if (refreshRunning.current) return;
    refreshRunning.current = true;
    try {
      const items = deduplicateNotifications(await api.notifications());
      onUnreadChange(items.filter((item) => !item.is_read).length);
      const unseen = !toast ? items.filter(
        (item) => !item.popup_shown_at && !knownIds.current.has(item.id),
      ) : [];
      // Treat the current response as one batch. Only its newest notification
      // may interrupt the user; older unseen rows must not become a toast queue.
      unseen.forEach((item) => rememberToast(item.id));
      const fresh = unseen[0];
      if (fresh) {
        const result = await api.claimNotificationPopup(fresh.id);
        if (result.claimed) {
          setToast(fresh);
        }
      }
    } catch {
      // Polling notifications must not interrupt the active page.
    } finally {
      refreshRunning.current = false;
    }
  }, [onUnreadChange, rememberToast, toast]);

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
    const rerouteOffers = toast.payload?.verified_offers || [];
    if (rerouteOffers.length) {
      const detail = {
        stationIds: rerouteOffers.map((item) => item.station_id),
        focusId: rerouteOffers[0].station_id,
        verifiedOffers: rerouteOffers,
        conversationId: null,
      };
      localStorage.setItem("smartcharging:agent-stations", JSON.stringify(detail));
      window.dispatchEvent(new CustomEvent("smartcharging:stations-highlighted", { detail }));
      router.push("/dashboard");
    } else if (toast.notification_type === "approval_required" && conversationId) onOpenChat(conversationId);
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

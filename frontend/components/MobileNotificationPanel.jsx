"use client";

import React from "react";
import { NotificationsView } from "@/components/NotificationsView";

export function MobileNotificationPanel({ collapsing, onOpenChat }) {
  return (
    <aside
      id="mobile-notification-panel"
      className={`mobile-notification-overlay${collapsing ? " is-collapsing" : ""}`}
      role="dialog"
      aria-modal="true"
      aria-label="Thông báo"
    >
      <div className="mobile-notification-panel">
        <NotificationsView compact onOpenChat={onOpenChat} />
      </div>
    </aside>
  );
}

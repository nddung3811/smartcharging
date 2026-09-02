import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NotificationsView } from "@/components/NotificationsView";
import { api } from "@/lib/api/domain";

vi.mock("@/lib/api/domain", () => ({
  api: {
    notifications: vi.fn(),
    markNotificationRead: vi.fn(),
    markAllNotificationsRead: vi.fn(),
  },
}));

vi.mock("@/components/AsyncState", () => ({
  LoadingBlock: () => <div>Đang tải</div>,
}));

describe("NotificationsView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.markNotificationRead.mockResolvedValue({});
    api.markAllNotificationsRead.mockResolvedValue({});
  });

  it("marks all notifications read and refreshes the shared list", async () => {
    api.notifications.mockResolvedValue([]);
    const refreshListener = vi.fn();
    window.addEventListener("smartcharging:notifications-refresh", refreshListener);
    render(<NotificationsView compact />);

    await screen.findByText("Chưa có thông báo.");
    fireEvent.click(screen.getByRole("button", { name: "Đánh dấu tất cả đã đọc" }));

    await waitFor(() => expect(api.markAllNotificationsRead).toHaveBeenCalledOnce());
    expect(api.notifications).toHaveBeenCalledTimes(2);
    expect(refreshListener).toHaveBeenCalledOnce();
    window.removeEventListener("smartcharging:notifications-refresh", refreshListener);
  });

  it("opens approval notifications in chat through the panel callback", async () => {
    api.notifications.mockResolvedValue([{
      id: "notification-1",
      title: "Cần phê duyệt",
      content: "Xác nhận thay đổi công suất",
      created_at: "2026-09-02T00:00:00Z",
      is_read: false,
      notification_type: "approval_required",
      payload: { conversation_id: "conversation-1" },
    }]);
    const onOpenChat = vi.fn();
    render(<NotificationsView compact onOpenChat={onOpenChat} />);

    fireEvent.click(await screen.findByRole("button", { name: "Mở trong chat" }));

    await waitFor(() => expect(onOpenChat).toHaveBeenCalledWith("conversation-1"));
    expect(api.markNotificationRead).toHaveBeenCalledWith("notification-1");
  });
});

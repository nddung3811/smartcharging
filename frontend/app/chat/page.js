"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function ChatRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    const conversationId = new URLSearchParams(window.location.search).get("conversation_id");
    const query = new URLSearchParams({ chat: "1" });
    if (conversationId) query.set("conversation_id", conversationId);
    router.replace(`/dashboard?${query.toString()}`);
  }, [router]);
  return <div className="page-loader"><span className="spinner" />Đang mở trợ lý sạc…</div>;
}

"use client";

import { useMemo } from "react";
import { safeMessageHtml } from "@/lib/message-markup";

export function RichMessage({ content }) {
  const html = useMemo(() => safeMessageHtml(content), [content]);
  return <div className="message-content" dangerouslySetInnerHTML={{ __html: html }} />;
}

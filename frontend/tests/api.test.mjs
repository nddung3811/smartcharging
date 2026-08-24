import assert from "node:assert/strict";
import test from "node:test";

import { productApi } from "../lib/api.js";

async function withFetch(response, action) {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => response;
  try {
    await action();
  } finally {
    globalThis.fetch = originalFetch;
  }
}

test("API errors use actionable Vietnamese copy instead of raw backend detail", async () => {
  await withFetch(new Response(JSON.stringify({ detail: "Product: Not Found." }), {
    status: 404,
    headers: { "Content-Type": "application/json" },
  }), async () => {
    await assert.rejects(productApi("/missing"), {
      message: "Không tìm thấy dữ liệu được yêu cầu.",
    });
  });
});

test("network errors remain distinct from server responses", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => { throw new TypeError("connection refused"); };
  try {
    await assert.rejects(productApi("/offline"), {
      message: "Không thể kết nối tới dịch vụ P-036.",
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("timed requests return a recoverable timeout message", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (_url, options) => new Promise((_resolve, reject) => {
    options.signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
  });
  try {
    await assert.rejects(productApi("/slow", { timeoutMs: 1 }), {
      message: "Yêu cầu tới dịch vụ P-036 mất quá lâu. Hãy thử lại.",
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

import { describe, expect, it } from "vitest";

import { proxyRequestHeaders, proxyResponseHeaders } from "@/lib/api/proxy-headers";

describe("API proxy compression boundary", () => {
  it("does not forward browser zstd negotiation to the backend", () => {
    const headers = proxyRequestHeaders({
      "Accept-Encoding": "gzip, deflate, br, zstd",
      Authorization: "Bearer test-token",
    });

    expect(headers.has("accept-encoding")).toBe(false);
    expect(headers.get("authorization")).toBe("Bearer test-token");
  });

  it("removes transport encoding after fetch has decoded the response", () => {
    const headers = proxyResponseHeaders({
      "Content-Encoding": "gzip",
      "Content-Type": "application/json",
    });

    expect(headers.has("content-encoding")).toBe(false);
    expect(headers.get("content-type")).toBe("application/json");
    expect(headers.get("cache-control")).toBe("no-cache, no-transform");
  });
});

import { proxyRequestHeaders, proxyResponseHeaders } from "@/lib/api/proxy-headers";

const BACKEND_URL = (
  process.env.BACKEND_INTERNAL_URL || "http://localhost:8000"
).replace(/\/$/, "");

const REQUEST_BODY_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

async function proxy(request) {
  const target = new URL(`${BACKEND_URL}${request.nextUrl.pathname}`);
  target.search = request.nextUrl.search;
  const headers = proxyRequestHeaders(request.headers);

  const upstream = await fetch(target, {
    method: request.method,
    headers,
    body: REQUEST_BODY_METHODS.has(request.method)
      ? await request.arrayBuffer()
      : undefined,
    cache: "no-store",
    signal: request.signal,
  });

  const responseHeaders = proxyResponseHeaders(upstream.headers);
  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

export const dynamic = "force-dynamic";
export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const OPTIONS = proxy;

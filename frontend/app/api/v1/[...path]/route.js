const BACKEND_URL = (
  process.env.BACKEND_INTERNAL_URL || "http://localhost:8000"
).replace(/\/$/, "");

const REQUEST_BODY_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const STRIPPED_REQUEST_HEADERS = new Set(["connection", "content-length", "host"]);
const STRIPPED_RESPONSE_HEADERS = new Set([
  "connection",
  "content-encoding",
  "content-length",
  "transfer-encoding",
]);

async function proxy(request) {
  const target = new URL(`${BACKEND_URL}${request.nextUrl.pathname}`);
  target.search = request.nextUrl.search;
  const headers = new Headers(request.headers);
  for (const name of STRIPPED_REQUEST_HEADERS) headers.delete(name);

  const upstream = await fetch(target, {
    method: request.method,
    headers,
    body: REQUEST_BODY_METHODS.has(request.method)
      ? await request.arrayBuffer()
      : undefined,
    cache: "no-store",
    signal: request.signal,
  });

  const responseHeaders = new Headers(upstream.headers);
  for (const name of STRIPPED_RESPONSE_HEADERS) responseHeaders.delete(name);
  responseHeaders.set("Cache-Control", "no-cache, no-transform");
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

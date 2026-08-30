const STRIPPED_REQUEST_HEADERS = new Set([
  "accept-encoding",
  "connection",
  "content-length",
  "host",
]);

const STRIPPED_RESPONSE_HEADERS = new Set([
  "connection",
  "content-encoding",
  "content-length",
  "transfer-encoding",
]);

export function proxyRequestHeaders(input) {
  const headers = new Headers(input);
  for (const name of STRIPPED_REQUEST_HEADERS) headers.delete(name);
  return headers;
}

export function proxyResponseHeaders(input) {
  const headers = new Headers(input);
  for (const name of STRIPPED_RESPONSE_HEADERS) headers.delete(name);
  headers.set("Cache-Control", "no-cache, no-transform");
  return headers;
}

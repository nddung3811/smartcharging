from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response

LOGGER = logging.getLogger("p036.http")
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class HttpMetrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts: dict[tuple[str, str], int] = defaultdict(int)
        self._duration_ms: dict[str, float] = defaultdict(float)

    @staticmethod
    def route_group(path: str) -> str:
        if path in {"/health", "/ready", "/metrics"}:
            return path.removeprefix("/")
        if path.startswith("/api/product/v2/driver"):
            return "driver_v2"
        if path.startswith("/api/product/v2/operator"):
            return "operator_v2"
        if path.startswith("/api/product/v2/stations"):
            return "stations_v2"
        if path.startswith("/api/product"):
            return "legacy_product"
        return "other"

    def observe(self, path: str, status_code: int, duration_ms: float) -> None:
        route = self.route_group(path)
        status_class = f"{status_code // 100}xx"
        with self._lock:
            self._counts[(route, status_class)] += 1
            self._duration_ms[route] += duration_ms

    def render(self) -> str:
        with self._lock:
            count_lines = [
                f'p036_http_requests_total{{route="{route}",status="{status_class}"}} {count}'
                for (route, status_class), count in sorted(self._counts.items())
            ]
            duration_lines = [
                f'p036_http_request_duration_milliseconds_sum{{route="{route}"}} {duration:.2f}'
                for route, duration in sorted(self._duration_ms.items())
            ]
        return "\n".join(
            [
                "# HELP p036_http_requests_total HTTP requests grouped without high-cardinality IDs.",
                "# TYPE p036_http_requests_total counter",
                *count_lines,
                "# HELP p036_http_request_duration_milliseconds_sum Total HTTP duration in milliseconds.",
                "# TYPE p036_http_request_duration_milliseconds_sum counter",
                *duration_lines,
                "",
            ]
        )


HTTP_METRICS = HttpMetrics()


class HttpHardeningMiddleware(BaseHTTPMiddleware):
    """Bound payloads, rate-limit abuse-prone routes, and emit correlation logs."""

    def __init__(self, app, *, max_request_bytes: int | None = None) -> None:
        super().__init__(app)
        self.max_request_bytes = max_request_bytes or int(os.getenv("P036_MAX_REQUEST_BYTES", "65536"))
        self._attempts: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    @staticmethod
    def _limit(path: str) -> tuple[int, int] | None:
        if path.endswith("/operator/session") or path.endswith("/driver/session") or path.endswith("/driver/accounts"):
            return 10, 60
        if path.endswith("/conversation") or path.endswith("/assistant") or path.endswith("/explanations"):
            return 30, 60
        if path.endswith("/stations/search"):
            return 60, 60
        return None

    def _allowed(self, key: tuple[str, str], *, count: int, window_seconds: int, now: float) -> bool:
        with self._lock:
            attempts = self._attempts[key]
            threshold = now - window_seconds
            while attempts and attempts[0] <= threshold:
                attempts.popleft()
            if len(attempts) >= count:
                return False
            attempts.append(now)
            return True

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        started = time.perf_counter()
        supplied_id = request.headers.get("X-Request-ID", "")
        request_id = supplied_id if REQUEST_ID_PATTERN.fullmatch(supplied_id) else str(uuid.uuid4())
        response: Response

        content_length = request.headers.get("content-length")
        if request.method in {"POST", "PUT", "PATCH"} and content_length:
            try:
                too_large = int(content_length) > self.max_request_bytes
            except ValueError:
                too_large = True
            if too_large:
                response = JSONResponse(
                    {"error": {"code": "PAYLOAD_TOO_LARGE", "message": "request body exceeds the allowed size"}},
                    status_code=413,
                )
                response.headers["X-Request-ID"] = request_id
                return response

        limit = self._limit(request.url.path)
        client = request.client.host if request.client else "unknown"
        if limit and not self._allowed((client, request.url.path), count=limit[0], window_seconds=limit[1], now=time.monotonic()):
            response = JSONResponse(
                {"error": {"code": "RATE_LIMITED", "message": "too many requests"}},
                status_code=429,
                headers={"Retry-After": str(limit[1])},
            )
        else:
            request.state.request_id = request_id
            response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        HTTP_METRICS.observe(request.url.path, response.status_code, duration_ms)
        LOGGER.info(
            json.dumps(
                {
                    "event": "http_request",
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                },
                separators=(",", ":"),
            )
        )
        return response

"""API Gateway: the single entry point for every client request.

Responsibilities
  * Serves the web frontend (static files).
  * Rate limiting with a token bucket per client IP  -> HTTP 429.
  * Adds a unique X-Request-ID to every request (tracing).
  * Routes /api/* to the load balancer and returns the answer.
  * Exposes /gateway/status (backends, rate limiter, cache).
"""
import json
import mimetypes
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

from .load_balancer import NoBackendAvailable, RoundRobinBalancer


class TokenBucketRateLimiter:
    """Each client has a bucket of `capacity` tokens, refilled at `rate` tokens/second.
    A request costs one token; an empty bucket means 'too many requests'."""

    def __init__(self, rate: float = 10.0, capacity: int = 30, clock: Callable = time.monotonic):
        self.rate = rate
        self.capacity = capacity
        self._clock = clock
        self._buckets = {}            # client -> (tokens, last_time)
        self._lock = threading.Lock()
        self.rejected = 0

    def allow(self, client: str) -> bool:
        now = self._clock()
        with self._lock:
            tokens, last = self._buckets.get(client, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.rate)
            if tokens < 1:
                self._buckets[client] = (tokens, now)
                self.rejected += 1
                return False
            self._buckets[client] = (tokens - 1, now)
            return True


def make_gateway_handler(balancer: RoundRobinBalancer, limiter: TokenBucketRateLimiter,
                         static_dir: Path, extra_status: Callable = dict):
    static_dir = Path(static_dir).resolve()
    counters = {"requests": 0}
    lock = threading.Lock()

    class GatewayHandler(BaseHTTPRequestHandler):
        server_version = "BugTrackerGateway/1.0"

        def log_message(self, fmt, *args):
            pass

        def _send(self, status: int, body: bytes, content_type: str, extra: dict = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload, extra: dict = None) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json", extra)

        def _static(self) -> None:
            rel = self.path.split("?")[0].lstrip("/") or "index.html"
            target = (static_dir / rel).resolve()
            outside = static_dir not in target.parents
            if outside or not target.is_file():
                self._json(404, {"error": "not found"})
                return
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self._send(200, target.read_bytes(), ctype)

        def _handle(self) -> None:
            with lock:
                counters["requests"] += 1
            request_id = self.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
            trace = {"X-Request-ID": request_id}

            if self.path.startswith("/gateway/status"):
                self._json(200, {
                    "requests": counters["requests"],
                    "backends": balancer.status(),
                    "rate_limiter": {"rate_per_sec": limiter.rate, "capacity": limiter.capacity,
                                     "rejected": limiter.rejected},
                    **extra_status(),
                }, trace)
                return
            if not self.path.startswith("/api/"):
                if self.command == "GET":
                    self._static()
                else:
                    self._json(405, {"error": "method not allowed"})
                return

            if not limiter.allow(self.client_address[0]):
                self._json(429, {"error": "rate limit exceeded, slow down"}, {**trace, "Retry-After": "1"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            headers = {"Content-Type": "application/json", "X-Request-ID": request_id}
            try:
                status, resp_headers, data, backend = balancer.forward(self.command, self.path, body, headers)
            except NoBackendAvailable:
                self._json(503, {"error": "service unavailable"}, trace)
                return
            self._send(status, data, resp_headers.get("Content-Type", "application/json"),
                       {**trace, "X-Served-By": backend})

        do_GET = do_POST = do_PATCH = do_DELETE = _handle

    return GatewayHandler


def create_gateway_server(host: str, port: int, balancer, limiter, static_dir, extra_status=dict):
    server = ThreadingHTTPServer((host, port), make_gateway_handler(balancer, limiter, static_dir, extra_status))
    server.daemon_threads = True
    return server

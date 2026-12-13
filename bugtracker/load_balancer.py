"""Round-robin load balancer with health checks and retry.

* Requests are sent to backends in turn: 1, 2, 1, 2, ...
* A background thread calls GET /api/health on every backend; a backend that
  fails is marked DOWN and skipped until it answers again.
* If a request to a backend fails with a connection error, the balancer marks it
  DOWN and retries the same request on the next healthy backend.
"""
import http.client
import itertools
import threading
from dataclasses import dataclass


class NoBackendAvailable(Exception):
    pass


@dataclass
class Backend:
    name: str
    host: str
    port: int
    healthy: bool = True
    served: int = 0
    failures: int = 0

    def to_dict(self) -> dict:
        return {"name": self.name, "address": f"{self.host}:{self.port}", "healthy": self.healthy,
                "served": self.served, "failures": self.failures}


class RoundRobinBalancer:
    def __init__(self, backends: list, timeout: float = 5.0):
        if not backends:
            raise ValueError("at least one backend is required")
        self.backends = list(backends)
        self.timeout = timeout
        self._counter = itertools.count()
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def next_backend(self) -> Backend:
        with self._lock:
            n = len(self.backends)
            start = next(self._counter)
            for i in range(n):
                backend = self.backends[(start + i) % n]
                if backend.healthy:
                    return backend
        raise NoBackendAvailable("no healthy backend")

    def _send(self, backend: Backend, method: str, path: str, body: bytes, headers: dict):
        conn = http.client.HTTPConnection(backend.host, backend.port, timeout=self.timeout)
        try:
            conn.request(method, path, body=body or None, headers=headers)
            resp = conn.getresponse()
            return resp.status, dict(resp.getheaders()), resp.read()
        finally:
            conn.close()

    def forward(self, method: str, path: str, body: bytes = b"", headers: dict = None):
        """Returns (status, headers, body, backend_name)."""
        headers = headers or {}
        for _ in range(len(self.backends)):
            backend = self.next_backend()
            try:
                status, resp_headers, data = self._send(backend, method, path, body, headers)
                with self._lock:
                    backend.served += 1
                return status, resp_headers, data, backend.name
            except (OSError, http.client.HTTPException):
                with self._lock:
                    backend.healthy = False
                    backend.failures += 1
        raise NoBackendAvailable("all backends failed")

    def check_health(self) -> None:
        for backend in self.backends:
            try:
                status, _, _ = self._send(backend, "GET", "/api/health", b"", {})
                ok = status == 200
            except (OSError, http.client.HTTPException):
                ok = False
            with self._lock:
                backend.healthy = ok

    def start_health_checks(self, interval: float = 3.0) -> threading.Thread:
        def loop():
            while not self._stop.wait(interval):
                self.check_health()
        thread = threading.Thread(target=loop, name="health-checker", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> list:
        with self._lock:
            return [b.to_dict() for b in self.backends]

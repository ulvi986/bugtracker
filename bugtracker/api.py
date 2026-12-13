"""Backend REST API (one instance of the application server).

Several instances run behind the load balancer. Each one answers with the
header  X-Served-By: <instance name>  so you can watch the load balancing.

Endpoints
  GET    /api/health
  GET    /api/bugs?status=Open&priority=high
  POST   /api/bugs                       {"title","description","priority"}
  GET    /api/bugs/{id}
  PATCH  /api/bugs/{id}/status           {"status": "In Progress"}
  PATCH  /api/bugs/{id}/validity         {"validity": "valid" | "invalid"}
  GET    /api/stats
  POST   /api/analyze                    {"title","description"}
  GET    /api/graph
  POST   /api/dependencies               {"blocker_id", "blocked_id"}
  DELETE /api/dependencies/{blocker}/{blocked}
  GET    /api/cache
"""
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .models import ConflictError, NotFoundError, ValidationError
from .service import BugService

MAX_BODY = 64 * 1024


class Router:
    def __init__(self):
        self.routes = []   # (method, compiled regex, handler)

    def add(self, method: str, pattern: str, handler) -> None:
        regex = "^" + re.sub(r"{(\w+)}", r"(?P<\1>\\d+)", pattern) + "$"
        self.routes.append((method, re.compile(regex), handler))

    def match(self, method: str, path: str):
        path_found = False
        for m, regex, handler in self.routes:
            found = regex.match(path)
            if found:
                path_found = True
                if m == method:
                    return handler, {k: int(v) for k, v in found.groupdict().items()}
        return (None, 405) if path_found else (None, 404)


def build_router(service: BugService, instance: str) -> Router:
    r = Router()
    r.add("GET", "/api/health", lambda q, b: (200, {"status": "ok", "instance": instance}))
    r.add("GET", "/api/bugs", lambda q, b: (200, service.list_bugs(q.get("status"), q.get("priority"))))
    r.add("POST", "/api/bugs",
          lambda q, b: (201, service.create_bug(b.get("title"), b.get("description"), b.get("priority"))))
    r.add("GET", "/api/bugs/{id}", lambda q, b, id: (200, service.get_bug(id)))
    r.add("PATCH", "/api/bugs/{id}/status", lambda q, b, id: (200, service.change_status(id, b.get("status"))))
    r.add("PATCH", "/api/bugs/{id}/validity",
          lambda q, b, id: (200, service.set_validity(id, b.get("validity"))))
    r.add("GET", "/api/stats", lambda q, b: (200, service.stats()))
    r.add("POST", "/api/analyze",
          lambda q, b: (200, service.analyze(b.get("title"), b.get("description", ""))))
    r.add("GET", "/api/graph", lambda q, b: (200, service.graph()))
    r.add("POST", "/api/dependencies",
          lambda q, b: (201, service.add_dependency(b.get("blocker_id"), b.get("blocked_id"))))
    r.add("DELETE", "/api/dependencies/{blocker}/{blocked}",
          lambda q, b, blocker, blocked: (204, service.remove_dependency(blocker, blocked)))
    r.add("GET", "/api/cache", lambda q, b: (200, service.cache.stats()))
    return r


def make_handler(service: BugService, instance: str):
    router = build_router(service, instance)

    class ApiHandler(BaseHTTPRequestHandler):
        server_version = "BugTrackerAPI/1.0"

        def log_message(self, fmt, *args):  # keep the console quiet
            pass

        def _send(self, status: int, payload=None) -> None:
            body = b"" if payload is None or status == 204 else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Served-By", instance)
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ValidationError("request body too large")
            if length == 0:
                return {}
            try:
                data = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise ValidationError("body must be valid JSON") from None
            if not isinstance(data, dict):
                raise ValidationError("body must be a JSON object")
            return data

        def _dispatch(self) -> None:
            url = urlparse(self.path)
            handler, params = router.match(self.command, url.path.rstrip("/") or "/")
            if handler is None:
                self._send(params, {"error": "not found" if params == 404 else "method not allowed"})
                return
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                body = self._read_json() if self.command in ("POST", "PATCH", "PUT") else {}
                status, payload = handler(query, body, **params)
                self._send(status, payload)
            except ValidationError as e:
                self._send(400, {"error": str(e)})
            except NotFoundError as e:
                self._send(404, {"error": str(e)})
            except ConflictError as e:
                self._send(409, {"error": str(e)})
            except Exception as e:  # noqa: BLE001 - last line of defence
                self._send(500, {"error": f"internal error: {e.__class__.__name__}"})

        do_GET = do_POST = do_PATCH = do_DELETE = _dispatch

    return ApiHandler


def create_backend_server(host: str, port: int, service: BugService, instance: str) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(service, instance))
    server.daemon_threads = True
    return server

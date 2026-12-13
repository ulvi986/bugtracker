"""Integration tests: real HTTP servers (gateway + 2 backends) on free ports."""
import http.client
import json
import threading
import unittest
from pathlib import Path

from bugtracker.api import create_backend_server
from bugtracker.gateway import TokenBucketRateLimiter, create_gateway_server
from bugtracker.load_balancer import Backend, NoBackendAvailable, RoundRobinBalancer
from tests.helpers import TempDatabases

STATIC = Path(__file__).resolve().parent.parent / "static"


class FakeClock:
    now = 0.0

    def __call__(self):
        return self.now


class RateLimiterTest(unittest.TestCase):
    def test_token_bucket(self):
        clock = FakeClock()
        limiter = TokenBucketRateLimiter(rate=1, capacity=2, clock=clock)
        self.assertTrue(limiter.allow("ip"))
        self.assertTrue(limiter.allow("ip"))
        self.assertFalse(limiter.allow("ip"))      # bucket empty
        self.assertTrue(limiter.allow("other"))    # separate bucket per client
        clock.now = 1.0                            # one token refilled
        self.assertTrue(limiter.allow("ip"))


class BalancerUnitTest(unittest.TestCase):
    def test_round_robin_skips_unhealthy(self):
        a, b, c = Backend("a", "x", 1), Backend("b", "x", 2), Backend("c", "x", 3)
        lb = RoundRobinBalancer([a, b, c])
        self.assertEqual([lb.next_backend().name for _ in range(4)], ["a", "b", "c", "a"])
        b.healthy = False
        self.assertNotIn("b", [lb.next_backend().name for _ in range(4)])
        a.healthy = c.healthy = False
        with self.assertRaises(NoBackendAvailable):
            lb.next_backend()


class SystemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = TempDatabases()
        service = cls.db.service()
        cls.backends = [create_backend_server("127.0.0.1", 0, service, f"backend-{i}") for i in (1, 2)]
        for s in cls.backends:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        cls.lb = RoundRobinBalancer([Backend(f"backend-{i}", "127.0.0.1", s.server_address[1])
                                     for i, s in enumerate(cls.backends, 1)])
        cls.gateway = create_gateway_server("127.0.0.1", 0, cls.lb, TokenBucketRateLimiter(100, 100), STATIC)
        threading.Thread(target=cls.gateway.serve_forever, daemon=True).start()
        cls.port = cls.gateway.server_address[1]

    @classmethod
    def tearDownClass(cls):
        for s in cls.backends + [cls.gateway]:
            s.shutdown()
            s.server_close()
        cls.db.close()

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=json.dumps(body) if body is not None else None,
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        return resp.status, dict(resp.getheaders()), json.loads(raw) if raw and resp.status != 204 else None

    def test_full_flow(self):
        status, _, bug = self.call("POST", "/api/bugs", {"title": "Crash on save", "priority": "high"})
        self.assertEqual(status, 201)
        status, _, bug = self.call("PATCH", f"/api/bugs/{bug['id']}/status", {"status": "In Progress"})
        self.assertEqual((status, bug["status"]), (200, "In Progress"))
        status, _, bugs = self.call("GET", "/api/bugs?status=In%20Progress")
        self.assertIn(bug["id"], [b["id"] for b in bugs])
        status, _, stats = self.call("GET", "/api/stats")
        self.assertGreaterEqual(stats["in_progress"], 1)

    def test_load_is_balanced_and_traced(self):
        served = {self.call("GET", "/api/health")[1]["X-Served-By"] for _ in range(4)}
        self.assertEqual(served, {"backend-1", "backend-2"})
        self.assertIn("X-Request-ID", self.call("GET", "/api/health")[1])

    def test_errors_map_to_status_codes(self):
        self.assertEqual(self.call("POST", "/api/bugs", {"title": "", "priority": "low"})[0], 400)
        self.assertEqual(self.call("GET", "/api/bugs/99999")[0], 404)
        self.assertEqual(self.call("DELETE", "/api/bugs")[0], 405)

    def test_analyze_endpoint(self):
        status, _, r = self.call("POST", "/api/analyze", {"title": "App crashes on startup", "description": ""})
        self.assertEqual((status, r["verdict"]), (200, "valid"))

    def test_gateway_serves_frontend(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/")
        resp = conn.getresponse()
        self.assertEqual(resp.status, 200)
        self.assertIn(b"Bug Tracker", resp.read())
        conn.close()
        self.assertEqual(self.call("GET", "/../run.py")[0], 404)


if __name__ == "__main__":
    unittest.main()

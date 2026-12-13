import unittest

from bugtracker.cache import TTLCache


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class TTLCacheTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.cache = TTLCache(max_size=2, ttl_seconds=10, clock=self.clock)

    def test_hit_and_miss_are_counted(self):
        self.assertIsNone(self.cache.get("a"))
        self.cache.set("a", 1)
        self.assertEqual(self.cache.get("a"), 1)
        self.assertEqual((self.cache.hits, self.cache.misses), (1, 1))

    def test_entry_expires_after_ttl(self):
        self.cache.set("a", 1)
        self.clock.now = 11
        self.assertIsNone(self.cache.get("a"))

    def test_least_recently_used_is_evicted(self):
        self.cache.set("a", 1)
        self.cache.set("b", 2)
        self.cache.get("a")          # "a" is now newer than "b"
        self.cache.set("c", 3)       # evicts "b"
        self.assertIsNone(self.cache.get("b"))
        self.assertEqual(self.cache.get("a"), 1)
        self.assertEqual(self.cache.evictions, 1)

    def test_get_or_load_calls_loader_once(self):
        calls = []
        loader = lambda: calls.append(1) or "value"
        self.cache.get_or_load("k", loader)
        self.cache.get_or_load("k", loader)
        self.assertEqual(len(calls), 1)

    def test_invalidate_prefix(self):
        self.cache = TTLCache(max_size=10, clock=self.clock)
        self.cache.set("bugs:1", 1)
        self.cache.set("bugs:2", 2)
        self.cache.set("stats", 3)
        self.assertEqual(self.cache.invalidate_prefix("bugs:"), 2)
        self.assertEqual(self.cache.get("stats"), 3)


if __name__ == "__main__":
    unittest.main()

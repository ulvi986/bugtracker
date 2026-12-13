import unittest

from bugtracker.models import ConflictError, NotFoundError, ValidationError
from tests.helpers import TempDatabases


class BugServiceTest(unittest.TestCase):
    def setUp(self):
        self.db = TempDatabases()
        self.service = self.db.service()

    def tearDown(self):
        self.db.close()

    def add(self, title, priority="medium"):
        return self.service.create_bug(title, "", priority)["id"]

    def test_create_bug_starts_open(self):
        bug = self.service.create_bug("Crash on save", "details", "high")
        self.assertEqual((bug["status"], bug["priority"]), ("Open", "high"))

    def test_create_bug_validates(self):
        with self.assertRaises(ValidationError):
            self.service.create_bug("", "", "high")

    def test_change_status_and_stats(self):
        a, b = self.add("Bug A"), self.add("Bug B")
        self.service.change_status(a, "In Progress")
        self.service.change_status(b, "Closed")
        self.assertEqual(self.service.stats(), {"open": 0, "in_progress": 1, "closed": 1, "total": 2})

    def test_cache_is_invalidated_after_write(self):
        self.add("Bug A")
        self.assertEqual(self.service.stats()["open"], 1)   # now cached
        self.add("Bug B")
        self.assertEqual(self.service.stats()["open"], 2)   # cache was cleared

    def test_filter(self):
        a = self.add("Bug A", "high")
        self.add("Bug B", "low")
        self.service.change_status(a, "Closed")
        self.assertEqual([b["title"] for b in self.service.list_bugs(status="Closed")], ["Bug A"])
        self.assertEqual([b["title"] for b in self.service.list_bugs(priority="low")], ["Bug B"])
        self.assertEqual(self.service.list_bugs(status="Open", priority="high"), [])

    def test_unknown_bug(self):
        with self.assertRaises(NotFoundError):
            self.service.change_status(999, "Closed")

    def test_cannot_close_bug_with_open_blocker(self):
        a, b = self.add("Blocker"), self.add("Blocked")
        self.service.add_dependency(a, b)
        with self.assertRaises(ConflictError):
            self.service.change_status(b, "Closed")
        self.service.change_status(a, "Closed")
        self.assertEqual(self.service.change_status(b, "Closed")["status"], "Closed")

    def test_cycle_is_rejected(self):
        a, b = self.add("Bug A"), self.add("Bug B")
        self.service.add_dependency(a, b)
        with self.assertRaises(ConflictError):
            self.service.add_dependency(b, a)

    def test_fix_order_prefers_high_priority(self):
        low, high, child = self.add("Low", "low"), self.add("High", "high"), self.add("Child")
        self.service.add_dependency(low, child)
        order = self.service.graph()["fix_order"]
        self.assertLess(order.index(high), order.index(low))
        self.assertLess(order.index(low), order.index(child))

    def test_analyze_finds_duplicate(self):
        existing = self.service.create_bug("Login fails with 500 error", "server error on login", "high")
        result = self.service.analyze("Login fails 500", "error when login")
        self.assertIn(existing["id"], [d["id"] for d in result["duplicates"]])

    def test_validity_feedback_retrains(self):
        bug = self.add("Some report")
        before = self.service.analyze("x title")["training_size"]
        self.service.set_validity(bug, "invalid")
        self.assertEqual(self.service.analyze("x title")["training_size"], before + 1)


if __name__ == "__main__":
    unittest.main()

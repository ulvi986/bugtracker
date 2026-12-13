import unittest

from bugtracker.models import Priority, Status
from tests.helpers import TempDatabases

NOW = "2026-01-01T00:00:00+00:00"


class ReplicationTest(unittest.TestCase):
    def setUp(self):
        self.db = TempDatabases()
        self.repo = self.db.repo

    def tearDown(self):
        self.db.close()

    def test_write_goes_to_both_databases(self):
        bug = self.repo.add("Crash", "", Priority.HIGH, NOW)
        for database in (self.db.primary, self.db.replica):
            rows = database.query("SELECT id, title FROM bugs")
            self.assertEqual([(r["id"], r["title"]) for r in rows], [(bug.id, "Crash")])

    def test_reads_come_from_replica(self):
        self.repo.add("Crash", "", Priority.HIGH, NOW)
        self.db.replica.execute("UPDATE bugs SET title = 'from replica'")
        self.assertEqual(self.repo.list()[0].title, "from replica")

    def test_resync_rebuilds_replica(self):
        self.repo.add("Crash", "", Priority.HIGH, NOW)
        self.db.replica.execute("DELETE FROM bugs")
        self.repo.resync_replica()
        self.assertEqual(len(self.repo.list()), 1)

    def test_filters_and_counts(self):
        a = self.repo.add("A", "", Priority.HIGH, NOW)
        self.repo.add("B", "", Priority.LOW, NOW)
        self.repo.update_status(a.id, Status.CLOSED, NOW)
        self.assertEqual([b.title for b in self.repo.list(status=Status.CLOSED)], ["A"])
        self.assertEqual([b.title for b in self.repo.list(priority=Priority.LOW)], ["B"])
        self.assertEqual(self.repo.count_by_status(), {"Open": 1, "In Progress": 0, "Closed": 1})


if __name__ == "__main__":
    unittest.main()

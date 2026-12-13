import os
import tempfile

from bugtracker.cache import TTLCache
from bugtracker.repository import BugRepository, Database
from bugtracker.service import BugService


class TempDatabases:
    """Creates a primary + replica SQLite pair in a temp folder."""

    def __init__(self):
        self.dir = tempfile.TemporaryDirectory()
        self.primary = Database(os.path.join(self.dir.name, "primary.db"), "primary")
        self.replica = Database(os.path.join(self.dir.name, "replica.db"), "replica")
        self.repo = BugRepository(self.primary, self.replica)

    def service(self) -> BugService:
        return BugService(self.repo, TTLCache(), clock=lambda: "2026-01-01T00:00:00+00:00")

    def close(self):
        self.primary.close()
        self.replica.close()
        self.dir.cleanup()

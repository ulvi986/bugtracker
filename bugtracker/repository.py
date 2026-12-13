"""Data layer: two SQLite databases (primary + read replica).

* Every WRITE goes to the PRIMARY database and is then replicated
  (synchronously, statement by statement) to the REPLICA database.
* Every READ is served from the REPLICA ("read/write splitting").
* If the replica fails, reads fall back to the primary (failover).
* On start-up the replica is rebuilt from the primary with SQLite's
  backup API, so it can never stay out of date.
"""
import sqlite3
import threading
from typing import Optional

from .models import Bug, Priority, Status, Validity

SCHEMA = """
CREATE TABLE IF NOT EXISTS bugs (
    id          INTEGER PRIMARY KEY,
    title       TEXT    NOT NULL,
    description TEXT    NOT NULL DEFAULT '',
    priority    TEXT    NOT NULL CHECK (priority IN ('low','medium','high')),
    status      TEXT    NOT NULL CHECK (status IN ('Open','In Progress','Closed')),
    validity    TEXT    NOT NULL DEFAULT 'unknown',
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bugs_status   ON bugs(status);
CREATE INDEX IF NOT EXISTS idx_bugs_priority ON bugs(priority);
CREATE TABLE IF NOT EXISTS dependencies (
    blocker_id INTEGER NOT NULL REFERENCES bugs(id),
    blocked_id INTEGER NOT NULL REFERENCES bugs(id),
    PRIMARY KEY (blocker_id, blocked_id)
);
"""


class Database:
    """One SQLite database. A lock makes the single connection thread-safe."""

    def __init__(self, path: str, name: str):
        self.path = path
        self.name = name
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def execute(self, sql: str, params: tuple = ()) -> int:
        with self._lock, self.conn:  # "with conn" = commit / rollback
            return self.conn.execute(sql, params).lastrowid

    def query(self, sql: str, params: tuple = ()) -> list:
        with self._lock:
            return self.conn.execute(sql, params).fetchall()

    def copy_to(self, other: "Database") -> None:
        with self._lock, other._lock:
            self.conn.backup(other.conn)

    def close(self) -> None:
        self.conn.close()


def _row_to_bug(row) -> Bug:
    return Bug(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        priority=Priority(row["priority"]),
        status=Status(row["status"]),
        validity=Validity(row["validity"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class BugRepository:
    def __init__(self, primary: Database, replica: Database):
        self.primary = primary
        self.replica = replica
        self.replica_failures = 0

    # ---- replication helpers ---------------------------------------------
    def resync_replica(self) -> None:
        """Make the replica an exact copy of the primary."""
        self.primary.copy_to(self.replica)

    def _write(self, sql: str, params: tuple = ()) -> int:
        rowid = self.primary.execute(sql, params)
        self.replica.execute(sql, params)          # replicate the same statement
        return rowid

    def _read(self, sql: str, params: tuple = ()) -> list:
        try:
            return self.replica.query(sql, params)
        except sqlite3.Error:
            self.replica_failures += 1
            return self.primary.query(sql, params)   # failover to primary

    # ---- bugs ------------------------------------------------------------
    def add(self, title: str, description: str, priority: Priority, now: str) -> Bug:
        bug_id = self.primary.execute(
            "INSERT INTO bugs (title, description, priority, status, validity, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (title, description, priority.value, Status.OPEN.value, Validity.UNKNOWN.value, now, now),
        )
        # The replica gets the explicit id so both databases stay identical.
        self.replica.execute(
            "INSERT INTO bugs (id, title, description, priority, status, validity, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (bug_id, title, description, priority.value, Status.OPEN.value, Validity.UNKNOWN.value, now, now),
        )
        return Bug(bug_id, title, description, priority, Status.OPEN, Validity.UNKNOWN, now, now)

    def get(self, bug_id: int) -> Optional[Bug]:
        rows = self._read("SELECT * FROM bugs WHERE id = ?", (bug_id,))
        return _row_to_bug(rows[0]) if rows else None

    def list(self, status: Optional[Status] = None, priority: Optional[Priority] = None) -> list:
        sql, params = "SELECT * FROM bugs WHERE 1=1", []
        if status is not None:
            sql += " AND status = ?"
            params.append(status.value)
        if priority is not None:
            sql += " AND priority = ?"
            params.append(priority.value)
        sql += " ORDER BY id DESC"
        return [_row_to_bug(r) for r in self._read(sql, tuple(params))]

    def update_status(self, bug_id: int, status: Status, now: str) -> None:
        self._write("UPDATE bugs SET status = ?, updated_at = ? WHERE id = ?", (status.value, now, bug_id))

    def update_validity(self, bug_id: int, validity: Validity, now: str) -> None:
        self._write("UPDATE bugs SET validity = ?, updated_at = ? WHERE id = ?", (validity.value, now, bug_id))

    def count_by_status(self) -> dict:
        rows = self._read("SELECT status, COUNT(*) AS n FROM bugs GROUP BY status")
        counts = {s.value: 0 for s in Status}
        counts.update({r["status"]: r["n"] for r in rows})
        return counts

    def labeled(self) -> list:
        """Bugs a human already marked valid / invalid (extra ML training data)."""
        return [_row_to_bug(r) for r in self._read("SELECT * FROM bugs WHERE validity != 'unknown'")]

    # ---- dependencies (graph edges) --------------------------------------
    def add_dependency(self, blocker_id: int, blocked_id: int) -> None:
        self._write(
            "INSERT OR IGNORE INTO dependencies (blocker_id, blocked_id) VALUES (?, ?)",
            (blocker_id, blocked_id),
        )

    def remove_dependency(self, blocker_id: int, blocked_id: int) -> None:
        self._write(
            "DELETE FROM dependencies WHERE blocker_id = ? AND blocked_id = ?", (blocker_id, blocked_id)
        )

    def dependencies(self) -> list:
        rows = self._read("SELECT blocker_id, blocked_id FROM dependencies ORDER BY blocker_id, blocked_id")
        return [(r["blocker_id"], r["blocked_id"]) for r in rows]

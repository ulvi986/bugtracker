"""Business logic layer. The HTTP layer only calls these methods."""
import threading
from datetime import datetime, timezone
from typing import Callable, Optional

from .cache import TTLCache
from .graph import DependencyGraph
from .ml import BugAnalyzer
from .models import (
    ConflictError, NotFoundError, Status, ValidationError, Validity,
    parse_priority, parse_status, parse_validity, validate_new_bug,
)
from .repository import BugRepository


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class BugService:
    def __init__(self, repo: BugRepository, cache: Optional[TTLCache] = None,
                 analyzer: Optional[BugAnalyzer] = None, clock: Callable = utc_now):
        self.repo = repo
        self.cache = cache or TTLCache()
        self.analyzer = analyzer or BugAnalyzer()
        self.clock = clock
        self._model_dirty = True
        self._ml_lock = threading.Lock()

    # ---- helpers -----------------------------------------------------------
    def _require(self, bug_id: int):
        bug = self.repo.get(int(bug_id))
        if bug is None:
            raise NotFoundError(f"bug {bug_id} not found")
        return bug

    def _invalidate(self) -> None:
        """Every write changes lists, stats and the graph -> drop those keys."""
        for prefix in ("bugs:", "stats", "graph"):
            self.cache.invalidate_prefix(prefix)

    # ---- FR-1: add a bug ---------------------------------------------------
    def create_bug(self, title, description, priority) -> dict:
        title, description, prio = validate_new_bug(title, description, priority)
        bug = self.repo.add(title, description, prio, self.clock())
        self._invalidate()
        return bug.to_dict()

    def get_bug(self, bug_id: int) -> dict:
        bug = self._require(bug_id).to_dict()
        graph = self._graph()
        bug["blocked_by"] = sorted(graph.in_edges[bug["id"]])
        bug["blocks"] = sorted(graph.out_edges[bug["id"]])
        return bug

    # ---- FR-3: filter ------------------------------------------------------
    def list_bugs(self, status=None, priority=None) -> list:
        status = parse_status(status) if status else None
        priority = parse_priority(priority) if priority else None
        key = f"bugs:{status.value if status else '*'}:{priority.value if priority else '*'}"
        return self.cache.get_or_load(
            key, lambda: [b.to_dict() for b in self.repo.list(status, priority)]
        )

    # ---- FR-2: change status ----------------------------------------------
    def change_status(self, bug_id: int, status) -> dict:
        bug = self._require(bug_id)
        new_status = parse_status(status)
        if new_status == Status.CLOSED:
            open_blockers = [
                b for b in self._graph().in_edges[bug.id]
                if self.repo.get(b).status != Status.CLOSED
            ]
            if open_blockers:
                raise ConflictError(
                    f"bug {bug.id} cannot be closed: blocked by open bug(s) {sorted(open_blockers)}"
                )
        self.repo.update_status(bug.id, new_status, self.clock())
        self._invalidate()
        return self._require(bug.id).to_dict()

    # ---- FR-4: statistics --------------------------------------------------
    def stats(self) -> dict:
        def load():
            c = self.repo.count_by_status()
            return {
                "open": c[Status.OPEN.value],
                "in_progress": c[Status.IN_PROGRESS.value],
                "closed": c[Status.CLOSED.value],
                "total": sum(c.values()),
            }
        return self.cache.get_or_load("stats", load)

    # ---- ML: triage ---------------------------------------------------------
    def _retrain_if_needed(self) -> None:
        with self._ml_lock:
            if self._model_dirty:
                labeled = [(f"{b.title} {b.description}", b.validity.value, b.priority.value)
                           for b in self.repo.labeled()]
                self.analyzer.train(labeled)
                self._model_dirty = False

    def analyze(self, title, description="", exclude_id: Optional[int] = None) -> dict:
        if not isinstance(title, str) or not title.strip():
            raise ValidationError("title is required for analysis")
        self._retrain_if_needed()
        existing = [(b["id"], b["title"], f'{b["title"]} {b["description"]}')
                    for b in self.list_bugs() if b["id"] != exclude_id]
        return self.analyzer.analyze(title, description or "", existing)

    def set_validity(self, bug_id: int, validity) -> dict:
        bug = self._require(bug_id)
        self.repo.update_validity(bug.id, parse_validity(validity), self.clock())
        self._invalidate()
        self._model_dirty = True          # human feedback -> retrain next time
        return self._require(bug.id).to_dict()

    # ---- Graph: dependencies ------------------------------------------------
    def _graph(self) -> DependencyGraph:
        ids = [b["id"] for b in self.list_bugs()]
        return DependencyGraph(ids, self.repo.dependencies())

    def add_dependency(self, blocker_id, blocked_id) -> dict:
        try:
            blocker_id, blocked_id = int(blocker_id), int(blocked_id)
        except (TypeError, ValueError):
            raise ValidationError("blocker_id and blocked_id must be integers") from None
        self._require(blocker_id)
        self._require(blocked_id)
        if self._graph().would_create_cycle(blocker_id, blocked_id):
            raise ConflictError(
                f"dependency {blocker_id} -> {blocked_id} would create a cycle"
            )
        self.repo.add_dependency(blocker_id, blocked_id)
        self._invalidate()
        return {"blocker_id": blocker_id, "blocked_id": blocked_id}

    def remove_dependency(self, blocker_id, blocked_id) -> None:
        self.repo.remove_dependency(int(blocker_id), int(blocked_id))
        self._invalidate()

    def graph(self) -> dict:
        def load():
            bugs = {b["id"]: b for b in self.list_bugs()}
            g = self._graph()
            impact = {n: len(g.impacted_by(n)) for n in g.nodes}
            # Fix order: topological + among "ready" bugs prefer
            # high priority, then bugs that unblock the most others, then oldest.
            def key(n):
                return (-parse_priority(bugs[n]["priority"]).rank, -impact[n], n)
            unfinished = DependencyGraph(
                [n for n in g.nodes if bugs[n]["status"] != Status.CLOSED.value],
                [(a, b) for a, b in g.edges()
                 if bugs[a]["status"] != Status.CLOSED.value and bugs[b]["status"] != Status.CLOSED.value],
            )
            levels = g.levels()
            return {
                "nodes": [{"id": n, "title": bugs[n]["title"], "status": bugs[n]["status"],
                           "priority": bugs[n]["priority"], "level": levels[n],
                           "impact": impact[n]} for n in sorted(g.nodes)],
                "edges": [{"from": a, "to": b} for a, b in g.edges()],
                "fix_order": unfinished.topological_order(key),
            }
        return self.cache.get_or_load("graph", load)

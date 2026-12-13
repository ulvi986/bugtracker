"""Bug dependency graph.

An edge  A -> B  means "bug A BLOCKS bug B" (B cannot be closed before A).
The graph must stay a DAG (directed acyclic graph).

Algorithms used:
  * DFS reachability            -> reject an edge that would create a cycle
  * BFS                         -> all (transitive) blockers / all impacted bugs
  * Kahn's topological sort     -> recommended fix order (with a priority heap)
  * Longest path on a DAG       -> depth level of each bug (for drawing)
"""
import heapq
from collections import defaultdict, deque
from typing import Callable, Iterable, Optional


class DependencyGraph:
    def __init__(self, nodes: Iterable[int] = (), edges: Iterable[tuple] = ()):
        self.nodes = set(nodes)
        self.out_edges = defaultdict(set)   # blocker -> {blocked}
        self.in_edges = defaultdict(set)    # blocked -> {blocker}
        for a, b in edges:
            self.add_edge(a, b)

    def add_edge(self, blocker: int, blocked: int) -> None:
        self.nodes.update((blocker, blocked))
        self.out_edges[blocker].add(blocked)
        self.in_edges[blocked].add(blocker)

    def edges(self) -> list:
        return sorted((a, b) for a, bs in self.out_edges.items() for b in bs)

    # ---- DFS ---------------------------------------------------------------
    def has_path(self, start: int, goal: int) -> bool:
        """Iterative depth-first search: can we walk from start to goal?"""
        stack, seen = [start], set()
        while stack:
            node = stack.pop()
            if node == goal:
                return True
            if node in seen:
                continue
            seen.add(node)
            stack.extend(self.out_edges[node] - seen)
        return False

    def would_create_cycle(self, blocker: int, blocked: int) -> bool:
        # Adding blocker -> blocked closes a cycle if blocked already reaches blocker.
        return blocker == blocked or self.has_path(blocked, blocker)

    # ---- BFS ---------------------------------------------------------------
    def _bfs(self, start: int, adjacency) -> list:
        seen, queue, order = {start}, deque([start]), []
        while queue:
            for nxt in sorted(adjacency[queue.popleft()]):
                if nxt not in seen:
                    seen.add(nxt)
                    order.append(nxt)
                    queue.append(nxt)
        return order

    def all_blockers(self, node: int) -> list:
        """Every bug that must be fixed before `node` (direct + indirect)."""
        return self._bfs(node, self.in_edges)

    def impacted_by(self, node: int) -> list:
        """Every bug that waits (directly or indirectly) on `node`."""
        return self._bfs(node, self.out_edges)

    # ---- Topological sort (Kahn) --------------------------------------------
    def topological_order(self, key: Optional[Callable] = None) -> list:
        """Kahn's algorithm. Among bugs that are ready (no remaining blockers)
        the one with the smallest key() is taken first. Raises ValueError on a cycle."""
        key = key or (lambda n: n)
        indegree = {n: len(self.in_edges[n]) for n in self.nodes}
        ready = [(key(n), n) for n, d in indegree.items() if d == 0]
        heapq.heapify(ready)
        order = []
        while ready:
            _, node = heapq.heappop(ready)
            order.append(node)
            for nxt in self.out_edges[node]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    heapq.heappush(ready, (key(nxt), nxt))
        if len(order) != len(self.nodes):
            raise ValueError("graph contains a cycle")
        return order

    def has_cycle(self) -> bool:
        try:
            self.topological_order()
            return False
        except ValueError:
            return True

    def levels(self) -> dict:
        """Depth of each node = length of the longest blocker chain above it."""
        level = {n: 0 for n in self.nodes}
        for node in self.topological_order():
            for nxt in self.out_edges[node]:
                level[nxt] = max(level[nxt], level[node] + 1)
        return level

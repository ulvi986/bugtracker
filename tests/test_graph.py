import unittest

from bugtracker.graph import DependencyGraph


class DependencyGraphTest(unittest.TestCase):
    def setUp(self):
        # 1 -> 2 -> 4,  1 -> 3 -> 4,  5 alone
        self.g = DependencyGraph([1, 2, 3, 4, 5], [(1, 2), (1, 3), (2, 4), (3, 4)])

    def test_cycle_detection(self):
        self.assertTrue(self.g.would_create_cycle(4, 1))   # 1 already reaches 4
        self.assertTrue(self.g.would_create_cycle(2, 2))   # self loop
        self.assertFalse(self.g.would_create_cycle(5, 1))

    def test_transitive_blockers_bfs(self):
        self.assertEqual(self.g.all_blockers(4), [2, 3, 1])
        self.assertEqual(self.g.impacted_by(1), [2, 3, 4])
        self.assertEqual(self.g.impacted_by(5), [])

    def test_topological_order_respects_edges(self):
        order = self.g.topological_order()
        for a, b in self.g.edges():
            self.assertLess(order.index(a), order.index(b))

    def test_topological_order_uses_key_for_ties(self):
        # Prefer bug 3 over bug 2 when both are ready.
        order = self.g.topological_order(key=lambda n: -n)
        self.assertLess(order.index(3), order.index(2))

    def test_cycle_raises(self):
        g = DependencyGraph([1, 2], [(1, 2), (2, 1)])
        self.assertTrue(g.has_cycle())
        with self.assertRaises(ValueError):
            g.topological_order()

    def test_levels_are_longest_path(self):
        self.assertEqual(self.g.levels(), {1: 0, 2: 1, 3: 1, 4: 2, 5: 0})


if __name__ == "__main__":
    unittest.main()

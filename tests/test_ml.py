import unittest

from bugtracker.ml import BugAnalyzer, DuplicateDetector, NaiveBayesClassifier, tokenize


class TokenizeTest(unittest.TestCase):
    def test_lowercase_stopwords_and_stemming(self):
        self.assertEqual(tokenize("The App CRASHES when loading"), ["app", "crash", "load"])


class NaiveBayesTest(unittest.TestCase):
    def test_learns_simple_split(self):
        model = NaiveBayesClassifier().fit(
            ["crash error", "error exception crash", "add feature", "feature request please"],
            ["bug", "bug", "idea", "idea"],
        )
        self.assertEqual(model.predict("crash")[0], "bug")
        self.assertEqual(model.predict("new feature")[0], "idea")
        proba = model.predict_proba("crash")
        self.assertAlmostEqual(sum(proba.values()), 1.0)

    def test_fit_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            NaiveBayesClassifier().fit(["a"], [])


class AnalyzerTest(unittest.TestCase):
    def setUp(self):
        self.analyzer = BugAnalyzer()

    def test_real_bug_is_valid_and_high(self):
        r = self.analyzer.analyze("Application crashes and user data is lost", "500 error on save")
        self.assertEqual(r["verdict"], "valid")
        self.assertEqual(r["suggested_priority"], "high")

    def test_question_is_invalid(self):
        r = self.analyzer.analyze("How do I change my profile picture", "please explain")
        self.assertEqual(r["verdict"], "invalid")

    def test_cosmetic_bug_is_low(self):
        r = self.analyzer.analyze("Typo in button text", "spelling mistake")
        self.assertEqual(r["suggested_priority"], "low")

    def test_user_feedback_changes_model(self):
        text = "zorbax module glitch"
        self.analyzer.train([(text, "invalid", "low")] * 5)
        self.assertEqual(self.analyzer.analyze(text, "")["verdict"], "invalid")
        self.analyzer.train([(text, "valid", "high")] * 5)
        self.assertEqual(self.analyzer.analyze(text, "")["verdict"], "valid")


class DuplicateDetectorTest(unittest.TestCase):
    def test_finds_similar_bug(self):
        candidates = [
            (1, "Login fails", "Login fails with 500 error"),
            (2, "Typo", "Typo in footer"),
        ]
        found = DuplicateDetector().find("login fails error 500", candidates)
        self.assertEqual([d["id"] for d in found], [1])

    def test_no_candidates(self):
        self.assertEqual(DuplicateDetector().find("anything", []), [])


if __name__ == "__main__":
    unittest.main()

"""Machine-learning helpers (pure Python, no external libraries).

1. NaiveBayesClassifier  - Multinomial Naive Bayes with Laplace smoothing.
   Used twice:
     * validity model : is the report a real bug ("valid") or not ("invalid")?
     * priority model : suggests low / medium / high for valid reports.
2. DuplicateDetector     - TF-IDF vectors + cosine similarity to find
   bugs that already describe the same problem.
3. BugAnalyzer           - combines both into one "analyze" result.
"""
import math
import re
from collections import Counter, defaultdict

from .ml_seed import SEED_DATA

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "to", "of", "and", "or", "in", "on",
    "at", "for", "with", "by", "it", "this", "that", "i", "my", "me", "we", "you", "when",
    "after", "from", "as", "there", "do", "does", "not", "but", "so", "if", "has", "have",
}

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list:
    """lowercase -> split into words -> drop stopwords and 1-letter tokens -> light stemming."""
    tokens = []
    for word in _TOKEN_RE.findall(text.lower()):
        if word in STOPWORDS or len(word) < 2:
            continue
        for suffix in ("ing", "es", "ed", "s"):   # crashes -> crash, loading -> load
            if len(word) > len(suffix) + 2 and word.endswith(suffix):
                word = word[: -len(suffix)]
                break
        tokens.append(word)
    return tokens


class NaiveBayesClassifier:
    """P(class | words) ~ P(class) * prod P(word | class)   (computed in log space)."""

    def __init__(self, alpha: float = 1.0):
        self.alpha = alpha                       # Laplace smoothing
        self.class_counts = Counter()
        self.word_counts = defaultdict(Counter)  # class -> word -> count
        self.total_words = Counter()             # class -> number of words
        self.vocabulary = set()

    def fit(self, texts: list, labels: list) -> "NaiveBayesClassifier":
        if len(texts) != len(labels) or not texts:
            raise ValueError("texts and labels must be non-empty and the same length")
        for text, label in zip(texts, labels):
            tokens = tokenize(text)
            self.class_counts[label] += 1
            self.word_counts[label].update(tokens)
            self.total_words[label] += len(tokens)
            self.vocabulary.update(tokens)
        return self

    def _log_likelihood(self, word: str, label) -> float:
        v = len(self.vocabulary)
        return math.log((self.word_counts[label][word] + self.alpha) / (self.total_words[label] + self.alpha * v))

    def predict_proba(self, text: str) -> dict:
        tokens = tokenize(text)
        n_docs = sum(self.class_counts.values())
        scores = {}
        for label, count in self.class_counts.items():
            score = math.log(count / n_docs)                       # prior
            score += sum(self._log_likelihood(t, label) for t in tokens if t in self.vocabulary)
            scores[label] = score
        top = max(scores.values())                                 # log-sum-exp for stability
        exp = {k: math.exp(s - top) for k, s in scores.items()}
        total = sum(exp.values())
        return {k: v / total for k, v in exp.items()}

    def predict(self, text: str) -> tuple:
        proba = self.predict_proba(text)
        label = max(proba, key=proba.get)
        return label, proba[label]

    def explain(self, text: str, label, top_n: int = 3) -> list:
        """Words that pushed the decision towards `label` most (log-likelihood ratio)."""
        others = [c for c in self.class_counts if c != label]
        if not others:
            return []
        weights = {}
        for token in set(tokenize(text)):
            if token not in self.vocabulary:
                continue
            other = max(self._log_likelihood(token, c) for c in others)
            weights[token] = self._log_likelihood(token, label) - other
        best = sorted(weights.items(), key=lambda kv: kv[1], reverse=True)
        return [w for w, score in best[:top_n] if score > 0]


class DuplicateDetector:
    """TF-IDF + cosine similarity between the new report and existing bugs."""

    def __init__(self, threshold: float = 0.35):
        self.threshold = threshold

    @staticmethod
    def _vectors(docs: list) -> list:
        tokenized = [tokenize(d) for d in docs]
        n = len(docs)
        df = Counter(t for toks in tokenized for t in set(toks))
        idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        vectors = []
        for toks in tokenized:
            tf = Counter(toks)
            vectors.append({t: (c / len(toks)) * idf[t] for t, c in tf.items()} if toks else {})
        return vectors

    @staticmethod
    def cosine(a: dict, b: dict) -> float:
        dot = sum(v * b.get(k, 0.0) for k, v in a.items())
        norm = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
        return dot / norm if norm else 0.0

    def find(self, text: str, candidates: list, top_k: int = 3) -> list:
        """candidates: list of (id, title, text). Returns most similar above threshold."""
        if not candidates:
            return []
        vectors = self._vectors([text] + [c[2] for c in candidates])
        query = vectors[0]
        results = []
        for (bug_id, title, _), vec in zip(candidates, vectors[1:]):
            score = self.cosine(query, vec)
            if score >= self.threshold:
                results.append({"id": bug_id, "title": title, "similarity": round(score, 3)})
        results.sort(key=lambda r: r["similarity"], reverse=True)
        return results[:top_k]


class BugAnalyzer:
    def __init__(self, seed=SEED_DATA, duplicate_threshold: float = 0.35):
        self.seed = list(seed)
        self.duplicates = DuplicateDetector(duplicate_threshold)
        self.train([])

    def train(self, labeled_bugs: list) -> None:
        """labeled_bugs: list of (text, validity, priority) coming from users' decisions."""
        rows = self.seed + list(labeled_bugs)
        self.validity_model = NaiveBayesClassifier().fit([r[0] for r in rows], [r[1] for r in rows])
        valid = [r for r in rows if r[1] == "valid"]
        self.priority_model = NaiveBayesClassifier().fit([r[0] for r in valid], [r[2] for r in valid])
        self.training_size = len(rows)

    def analyze(self, title: str, description: str, existing: list = ()) -> dict:
        """existing: list of (id, title, text) for duplicate search."""
        text = f"{title} {description}".strip()
        verdict, confidence = self.validity_model.predict(text)
        priority, p_conf = self.priority_model.predict(text)
        return {
            "verdict": verdict,                         # "valid" | "invalid"
            "confidence": round(confidence, 3),
            "reasons": self.validity_model.explain(text, verdict),
            "suggested_priority": priority,
            "priority_confidence": round(p_conf, 3),
            "duplicates": self.duplicates.find(text, list(existing)),
            "training_size": self.training_size,
        }

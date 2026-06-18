"""
ml/log_clustering.py
-----------------------
Groups failing build logs by similarity so "47 failures this month" can
become "32 were the same flaky network timeout, 10 were a dependency
version conflict, 5 were genuinely new." Two embedding backends:

  - sentence-transformers (richer semantic embeddings) if installed
  - TF-IDF (sklearn, always available) as a dependency-light fallback

Clustering itself uses scikit-learn's KMeans by default (DBSCAN/HDBSCAN
would auto-pick cluster count, but require choosing an eps/min_samples
that's hard to set well on short, noisy log text -- KMeans with a
reasonable k and silhouette-based k selection is more predictable here).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score


def _normalize_log_line(line: str) -> str:
    """Strips volatile tokens (timestamps, hex hashes, line numbers, file
    paths with random temp dirs) so that two occurrences of the SAME
    underlying error don't get treated as different just because the
    timestamp or a generated temp path differs."""
    line = re.sub(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})?", "<TIMESTAMP>", line)
    line = re.sub(r"\b[0-9a-f]{7,40}\b", "<HASH>", line, flags=re.IGNORECASE)
    line = re.sub(r"/tmp/\S+", "<TMPPATH>", line)
    line = re.sub(r"\b\d+\b", "<NUM>", line)
    return line.strip()


def extract_error_signature(log_excerpt: str, max_lines: int = 15) -> str:
    """Pulls the most error-relevant lines out of a (potentially long) log
    tail -- lines mentioning error/exception/failed/traceback -- since
    clustering the whole log dilutes the signal with unrelated setup/build
    noise that's identical across both related and unrelated failures."""
    keywords = ("error", "exception", "fail", "traceback", "panic", "fatal")
    lines = log_excerpt.splitlines()
    relevant = [l for l in lines if any(k in l.lower() for k in keywords)]
    if not relevant:
        relevant = lines[-max_lines:]
    normalized = [_normalize_log_line(l) for l in relevant[:max_lines]]
    return "\n".join(normalized)


@dataclass
class ClusteringResult:
    labels: np.ndarray            # cluster id per input signature
    cluster_centers_text: dict     # cluster_id -> representative signature (closest to centroid)
    silhouette: float | None


class LogClusterer:
    def __init__(self, embedding_backend: str = "auto"):
        """embedding_backend: 'sentence-transformers', 'tfidf', or 'auto'
        (tries sentence-transformers, falls back to tfidf if unavailable)."""
        self.embedding_backend = embedding_backend
        self._st_model = None
        self._tfidf = None
        self._resolved_backend = None

    def _resolve_backend(self):
        if self._resolved_backend is not None:
            return self._resolved_backend

        if self.embedding_backend in ("auto", "sentence-transformers"):
            try:
                from sentence_transformers import SentenceTransformer
                self._st_model = SentenceTransformer("all-MiniLM-L6-v2")
                self._resolved_backend = "sentence-transformers"
                return self._resolved_backend
            except ImportError:
                if self.embedding_backend == "sentence-transformers":
                    raise

        self._resolved_backend = "tfidf"
        return self._resolved_backend

    def embed(self, texts: list[str]) -> np.ndarray:
        backend = self._resolve_backend()
        if backend == "sentence-transformers":
            return np.asarray(self._st_model.encode(texts))

        if self._tfidf is None:
            self._tfidf = TfidfVectorizer(max_features=512, ngram_range=(1, 2), min_df=1)
            return self._tfidf.fit_transform(texts).toarray()
        return self._tfidf.transform(texts).toarray()

    def cluster(self, signatures: list[str], k: int | None = None, k_range: tuple[int, int] = (2, 10)) -> ClusteringResult:
        """If k is None, picks the k in k_range with the best silhouette
        score -- a real (if simple) model-selection step rather than a
        hardcoded cluster count."""
        if len(signatures) < 2:
            return ClusteringResult(labels=np.zeros(len(signatures), dtype=int),
                                     cluster_centers_text={0: signatures[0] if signatures else ""},
                                     silhouette=None)

        embeddings = self.embed(signatures)
        max_k = min(k_range[1], len(signatures) - 1)
        min_k = min(k_range[0], max_k)

        if k is not None:
            best_k = k
        else:
            best_k, best_score = min_k, -1.0
            for candidate_k in range(min_k, max_k + 1):
                labels = KMeans(n_clusters=candidate_k, random_state=42, n_init=10).fit_predict(embeddings)
                if len(set(labels)) < 2:
                    continue
                score = silhouette_score(embeddings, labels)
                if score > best_score:
                    best_k, best_score = candidate_k, score

        kmeans = KMeans(n_clusters=best_k, random_state=42, n_init=10)
        labels = kmeans.fit_predict(embeddings)

        # representative text per cluster = signature closest to its centroid
        centers_text = {}
        for cluster_id in set(labels):
            idx_in_cluster = np.where(labels == cluster_id)[0]
            cluster_embeddings = embeddings[idx_in_cluster]
            centroid = kmeans.cluster_centers_[cluster_id]
            distances = np.linalg.norm(cluster_embeddings - centroid, axis=1)
            closest_idx = idx_in_cluster[np.argmin(distances)]
            centers_text[int(cluster_id)] = signatures[closest_idx]

        silhouette = silhouette_score(embeddings, labels) if len(set(labels)) > 1 else None
        return ClusteringResult(labels=labels, cluster_centers_text=centers_text, silhouette=silhouette)

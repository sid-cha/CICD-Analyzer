"""
tests/test_log_clustering.py
--------------------------------
Uses the tfidf backend explicitly (no sentence-transformers dependency
needed) so these run in any environment, including CI.
"""
from app.ml.log_clustering import LogClusterer, extract_error_signature

ECONNREFUSED_LOGS = [
    "Run tests\n2026-06-10T08:01:22Z Error: connect ECONNREFUSED 127.0.0.1:5432",
    "Run tests\n2026-06-11T14:22:01Z Error: connect ECONNREFUSED 127.0.0.1:5432",
    "Run tests\n2026-06-12T03:11:09Z Error: connect ECONNREFUSED 127.0.0.1:5432",
]
NPM_PEER_DEP_LOGS = [
    "npm install\n2026-06-10T09:00:00Z npm ERR! peer dep missing: react@^18.0.0",
    "npm install\n2026-06-13T11:00:00Z npm ERR! peer dep missing: react@^18.0.0",
]


def test_normalization_collapses_timestamps_and_numbers():
    sig_a = extract_error_signature(ECONNREFUSED_LOGS[0])
    sig_b = extract_error_signature(ECONNREFUSED_LOGS[1])
    # Different timestamps in the raw logs should normalize to identical signatures.
    assert sig_a == sig_b


def test_cluster_groups_similar_errors_together():
    logs = ECONNREFUSED_LOGS + NPM_PEER_DEP_LOGS
    signatures = [extract_error_signature(l) for l in logs]

    clusterer = LogClusterer(embedding_backend="tfidf")
    result = clusterer.cluster(signatures, k=2)

    labels = list(result.labels)
    # All 3 ECONNREFUSED logs should share a label, all 2 npm logs should
    # share a (different) label.
    assert labels[0] == labels[1] == labels[2]
    assert labels[3] == labels[4]
    assert labels[0] != labels[3]


def test_cluster_handles_single_signature():
    result = LogClusterer(embedding_backend="tfidf").cluster([extract_error_signature(ECONNREFUSED_LOGS[0])])
    assert len(result.labels) == 1
    assert result.silhouette is None


def test_cluster_handles_empty_input():
    result = LogClusterer(embedding_backend="tfidf").cluster([])
    assert len(result.labels) == 0

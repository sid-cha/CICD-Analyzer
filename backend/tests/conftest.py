"""
tests/conftest.py
--------------------
Shared fixtures. Tests for ml/ modules don't need these (they're pure
functions/classes with synthetic DataFrames) -- this is here for when
api/db-level tests are added.
"""
import pytest


@pytest.fixture
def synthetic_feature_df():
    """A small but structurally realistic feature DataFrame for ML tests,
    shared so test_failure_predictor.py and any future test don't each
    redefine their own generator."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(7)
    n = 300
    df = pd.DataFrame({
        "commit_diff_lines_added": rng.integers(0, 500, n),
        "commit_diff_lines_removed": rng.integers(0, 200, n),
        "files_changed": rng.integers(1, 30, n),
        "test_count": rng.integers(0, 100, n),
        "hour_of_day": rng.integers(0, 24, n),
        "day_of_week": rng.integers(0, 7, n),
        "is_weekend": rng.integers(0, 2, n),
        "author_recent_failure_rate": rng.uniform(0, 1, n),
        "branch_recent_failure_rate": rng.uniform(0, 1, n),
        "consecutive_prior_failures": rng.integers(0, 5, n),
        "is_main_branch": rng.integers(0, 2, n),
    })
    risk = (
        0.003 * df["commit_diff_lines_added"]
        + 1.2 * df["author_recent_failure_rate"]
        - 0.01 * df["test_count"]
        + rng.normal(0, 0.5, n)
    )
    df["failed"] = (risk > np.percentile(risk, 75)).astype(int)
    return df

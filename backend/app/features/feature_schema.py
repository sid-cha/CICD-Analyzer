"""
features/feature_schema.py
-----------------------------
Just the feature column list, kept dependency-free so ML code (which
should be testable without a database or web framework installed) doesn't
transitively import SQLAlchemy through feature_engineering.py.
"""
FEATURE_COLUMNS = [
    "commit_diff_lines_added",
    "commit_diff_lines_removed",
    "files_changed",
    "test_count",
    "hour_of_day",
    "day_of_week",
    "is_weekend",
    "author_recent_failure_rate",
    "branch_recent_failure_rate",
    "consecutive_prior_failures",
    "is_main_branch",
]

"""
scripts/generate_synthetic_data.py
--------------------------------------
Populates the DB with a fake repository, builds, and engineered features
so you can run training/clustering and poke at the API/dashboard without
needing real GitHub/GitLab tokens first. The failure patterns are
deliberately structured (not pure noise) so the trained model produces a
sensible, demoable result -- same approach used to validate
ml/failure_predictor.py during development.

Usage:
    python scripts/generate_synthetic_data.py --num-builds 300
"""
import argparse
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.base import Base, SessionLocal, engine  # noqa: E402
from app.db.models import Build, BuildFeature, BuildStatus, Provider, Repository  # noqa: E402

AUTHORS = ["alice", "bob", "carol", "dave", "erin"]
BRANCHES = ["main", "feature/payments", "feature/auth-refactor", "fix/flaky-test", "feature/search-v2"]

FAILURE_LOG_TEMPLATES = [
    "Run tests\n{ts} Error: connect ECONNREFUSED 127.0.0.1:5432\n  at TCPConnectWrap.afterConnect",
    "npm install\n{ts} npm ERR! peer dep missing: react@^18.0.0\nnpm ERR! Could not resolve dependency tree",
    "pytest\nFAILED tests/test_auth.py::test_login_expired_token - AssertionError: expected 401 got 200",
    "pytest\nFAILED tests/test_billing.py::test_refund - AssertionError: expected 401 got 200",
    "Run build\n{ts} TypeError: Cannot read properties of undefined (reading 'map')\n  at renderList (app.js:42)",
]


def random_timestamp(days_back: int) -> datetime:
    return datetime.utcnow() - timedelta(
        days=random.randint(0, days_back),
        hours=random.randint(0, 23),
        minutes=random.randint(0, 59),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--num-builds", type=int, default=300)
    parser.add_argument("--owner", default="demo-org")
    parser.add_argument("--repo", default="demo-app")
    args = parser.parse_args()

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    repo = db.query(Repository).filter_by(provider=Provider.github, owner=args.owner, name=args.repo).one_or_none()
    if repo is None:
        repo = Repository(provider=Provider.github, owner=args.owner, name=args.repo)
        db.add(repo)
        db.commit()
        db.refresh(repo)

    # Track rolling per-author/per-branch failure history as we go, so the
    # generated features are internally consistent with the generated labels
    # (mirrors what feature_engineering.py computes from real data).
    author_history: dict[str, list[bool]] = {a: [] for a in AUTHORS}
    branch_streak: dict[str, int] = {b: 0 for b in BRANCHES}

    builds_sorted_by_time = sorted(range(args.num_builds), key=lambda _: random_timestamp(90))

    for i, _ in enumerate(builds_sorted_by_time):
        author = random.choice(AUTHORS)
        branch = random.choices(BRANCHES, weights=[40, 20, 15, 10, 15])[0]
        started_at = random_timestamp(90)
        lines_added = random.randint(0, 500)
        lines_removed = random.randint(0, 200)
        files_changed = random.randint(1, 30)
        test_count = random.randint(0, 100)
        is_weekend = started_at.weekday() >= 5

        author_recent_failures = author_history[author][-10:]
        author_rate = sum(author_recent_failures) / len(author_recent_failures) if author_recent_failures else 0.0
        branch_rate = branch_streak[branch] / 5.0  # crude proxy correlated with the real streak feature below
        streak = branch_streak[branch]

        risk_score = (
            0.003 * lines_added
            + 0.15 * streak
            + 1.2 * author_rate
            + 0.8 * min(branch_rate, 1.0)
            - 0.01 * test_count
            + (0.3 if is_weekend else 0)
            + random.gauss(0, 0.5)
        )
        failed = risk_score > 1.2  # threshold tuned so overall failure rate lands around 20-25%

        status = BuildStatus.failure if failed else BuildStatus.success
        duration = max(30, random.gauss(300, 120))

        build = Build(
            repository_id=repo.id,
            external_id=str(100000 + i),
            branch=branch,
            commit_sha="".join(random.choices("0123456789abcdef", k=40)),
            author=author,
            status=status,
            started_at=started_at,
            finished_at=started_at + timedelta(seconds=duration),
            duration_seconds=duration,
            raw_log_excerpt=random.choice(FAILURE_LOG_TEMPLATES).format(ts=started_at.isoformat()) if failed else None,
        )
        db.add(build)
        db.commit()
        db.refresh(build)

        feature = BuildFeature(
            build_id=build.id,
            commit_diff_lines_added=lines_added,
            commit_diff_lines_removed=lines_removed,
            files_changed=files_changed,
            test_count=test_count,
            hour_of_day=started_at.hour,
            day_of_week=started_at.weekday(),
            is_weekend=is_weekend,
            author_recent_failure_rate=author_rate,
            branch_recent_failure_rate=min(branch_rate, 1.0),
            consecutive_prior_failures=streak,
            is_main_branch=(branch == "main"),
            failed=failed,
        )
        db.add(feature)
        db.commit()

        author_history[author].append(failed)
        branch_streak[branch] = branch_streak[branch] + 1 if failed else 0

    total_failed = db.query(Build).filter(Build.repository_id == repo.id, Build.status == BuildStatus.failure).count()
    print(f"Generated {args.num_builds} synthetic builds for {repo.full_name}.")
    print(f"Failure rate: {total_failed / args.num_builds:.1%}")
    print(f"\nNext: python -m app.ml.train --repository-id {repo.id}")

    db.close()


if __name__ == "__main__":
    main()

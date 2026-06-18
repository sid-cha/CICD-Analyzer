"""
ml/train.py
-------------
CLI entry point: pulls every labeled build for a repository (or all
repositories) out of the DB, trains a FailurePredictor, saves the model
artifact + a JSON training report, and prints a summary.

Usage:
    python -m app.ml.train --repository-id 1
    python -m app.ml.train --all-repositories --output artifacts/failure_predictor.joblib
"""
import argparse

from app.config import get_settings
from app.db.base import SessionLocal
from app.features.feature_engineering import build_feature_frame
from app.ml.failure_predictor import FailurePredictor

settings = get_settings()


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--repository-id", type=int)
    group.add_argument("--all-repositories", action="store_true")
    parser.add_argument("--output", default=settings.model_artifact_path)
    parser.add_argument("--report-output", default=None, help="Defaults to <output>.report.json")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        repo_id = None if args.all_repositories else args.repository_id
        df = build_feature_frame(db, repository_id=repo_id)
    finally:
        db.close()

    print(f"Pulled {len(df)} labeled builds.")
    if len(df) < settings.min_training_samples:
        raise SystemExit(
            f"Only {len(df)} labeled builds available, need at least "
            f"{settings.min_training_samples} (set MIN_TRAINING_SAMPLES to override). "
            f"Run a sync first, or lower the threshold if you're just experimenting."
        )

    predictor, report = FailurePredictor.train(df)
    predictor.save(args.output)
    report_path = args.report_output or f"{args.output}.report.json"
    predictor.save_report(report, report_path)

    print(f"\nModel saved to {args.output}")
    print(f"Report saved to {report_path}")
    print("\n=== Training report ===")
    for k, v in report.to_dict().items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()

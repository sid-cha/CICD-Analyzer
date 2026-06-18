"""
ml/failure_predictor.py
--------------------------
Gradient-boosted classifier predicting P(build fails) from the engineered
features in features/feature_engineering.py. Deliberately uses
scikit-learn's GradientBoostingClassifier rather than a deep model -- with
the ~10 tabular features here, GBMs reliably outperform neural nets and
are far cheaper to train/retrain as new build data comes in.

This module is self-contained and has no DB/FastAPI dependency, so it's
directly unit-testable with synthetic DataFrames (see tests/test_failure_predictor.py).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

from app.features.feature_schema import FEATURE_COLUMNS


@dataclass
class TrainingReport:
    accuracy: float
    precision: float
    recall: float
    f1: float
    roc_auc: float
    average_precision: float
    n_train: int
    n_test: int
    feature_importances: dict
    model_version: str

    def to_dict(self) -> dict:
        return {
            "accuracy": round(self.accuracy, 4),
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "roc_auc": round(self.roc_auc, 4),
            "average_precision": round(self.average_precision, 4),
            "n_train": self.n_train,
            "n_test": self.n_test,
            "feature_importances": self.feature_importances,
            "model_version": self.model_version,
        }


class FailurePredictor:
    def __init__(self, model: GradientBoostingClassifier | None = None, model_version: str = "unversioned"):
        self.model = model
        self.model_version = model_version

    @classmethod
    def train(
        cls,
        df: pd.DataFrame,
        test_size: float = 0.2,
        random_state: int = 42,
        model_version: str | None = None,
        **gbm_kwargs,
    ) -> tuple["FailurePredictor", TrainingReport]:
        """Trains on a DataFrame with FEATURE_COLUMNS + a 'failed' boolean
        column. Splits are stratified to preserve the failure rate in both
        train and test, since failures are usually the minority class and
        a naive random split can easily end up with too few failures in test."""
        if df["failed"].nunique() < 2:
            raise ValueError(
                "Training data has only one class (all success or all failure). "
                "Need both outcomes represented to train a meaningful classifier."
            )

        X = df[FEATURE_COLUMNS].astype(float)
        y = df["failed"].astype(int)

        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=test_size, random_state=random_state, stratify=y
        )

        default_kwargs = dict(
            n_estimators=150,
            max_depth=3,
            learning_rate=0.1,
            subsample=0.9,
            random_state=random_state,
        )
        default_kwargs.update(gbm_kwargs)
        model = GradientBoostingClassifier(**default_kwargs)
        model.fit(X_train, y_train)

        y_pred = model.predict(X_test)
        y_proba = model.predict_proba(X_test)[:, 1]

        precision, recall, f1, _ = precision_recall_fscore_support(y_test, y_pred, average="binary", zero_division=0)
        report = TrainingReport(
            accuracy=accuracy_score(y_test, y_pred),
            precision=precision,
            recall=recall,
            f1=f1,
            roc_auc=roc_auc_score(y_test, y_proba) if y_test.nunique() > 1 else float("nan"),
            average_precision=average_precision_score(y_test, y_proba) if y_test.nunique() > 1 else float("nan"),
            n_train=len(X_train),
            n_test=len(X_test),
            feature_importances=dict(zip(FEATURE_COLUMNS, [round(float(v), 4) for v in model.feature_importances_])),
            model_version=model_version or pd.Timestamp.utcnow().strftime("gbm-%Y%m%d-%H%M%S"),
        )

        predictor = cls(model=model, model_version=report.model_version)
        return predictor, report

    def predict_proba(self, features: dict) -> float:
        """Predicts failure probability for a single feature dict (the
        shape PredictionRequest in schemas.py produces)."""
        if self.model is None:
            raise RuntimeError("Model not loaded -- call .train() or .load() first")
        row = pd.DataFrame([{col: float(features.get(col, 0)) for col in FEATURE_COLUMNS}])
        return float(self.model.predict_proba(row)[0, 1])

    def explain(self, features: dict, top_k: int = 5) -> list[dict]:
        """Returns the top_k features contributing most to this specific
        prediction, ranked by (global feature importance × how far this
        instance's value is from the training-set mean). This is a cheap
        local-explanation proxy -- swap in SHAP's TreeExplainer for
        production-grade per-prediction attributions if you need them."""
        if self.model is None:
            raise RuntimeError("Model not loaded")

        importances = self.model.feature_importances_
        row = np.array([float(features.get(col, 0)) for col in FEATURE_COLUMNS])

        # Without the training distribution on hand at inference time we
        # approximate "unusualness" by magnitude for boolean/rate features
        # (already 0-1 scaled) and leave count features to importance alone.
        contributions = importances * (1 + np.abs(row))
        ranked_idx = np.argsort(contributions)[::-1][:top_k]

        return [
            {"feature": FEATURE_COLUMNS[i], "value": row[i], "importance": round(float(importances[i]), 4)}
            for i in ranked_idx
        ]

    def save(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": self.model, "model_version": self.model_version}, path)

    @classmethod
    def load(cls, path: str) -> "FailurePredictor":
        payload = joblib.load(path)
        return cls(model=payload["model"], model_version=payload["model_version"])

    def save_report(self, report: TrainingReport, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(report.to_dict(), indent=2))

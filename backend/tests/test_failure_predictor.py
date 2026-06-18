"""
tests/test_failure_predictor.py
-----------------------------------
These run against synthetic data (synthetic_feature_df fixture) and need
no DB/FastAPI -- only pandas/numpy/scikit-learn/joblib, so they can run in
CI without spinning up Postgres or Redis.
"""
import pytest

from app.features.feature_schema import FEATURE_COLUMNS
from app.ml.failure_predictor import FailurePredictor


def test_train_produces_reasonable_metrics(synthetic_feature_df):
    predictor, report = FailurePredictor.train(synthetic_feature_df, model_version="test")

    assert 0.0 <= report.accuracy <= 1.0
    assert 0.0 <= report.roc_auc <= 1.0
    # With a 75th-percentile threshold and real signal in the synthetic
    # data, the model should comfortably beat random guessing.
    assert report.roc_auc > 0.7
    assert set(report.feature_importances.keys()) == set(FEATURE_COLUMNS)


def test_train_rejects_single_class_data(synthetic_feature_df):
    single_class_df = synthetic_feature_df.copy()
    single_class_df["failed"] = 0
    with pytest.raises(ValueError):
        FailurePredictor.train(single_class_df)


def test_predict_proba_discriminates_high_vs_low_risk(synthetic_feature_df):
    predictor, _ = FailurePredictor.train(synthetic_feature_df, model_version="test")

    high_risk = {c: 0 for c in FEATURE_COLUMNS}
    high_risk.update({"commit_diff_lines_added": 480, "author_recent_failure_rate": 0.95, "test_count": 0})

    low_risk = {c: 0 for c in FEATURE_COLUMNS}
    low_risk.update({"commit_diff_lines_added": 5, "author_recent_failure_rate": 0.0, "test_count": 95})

    high_prob = predictor.predict_proba(high_risk)
    low_prob = predictor.predict_proba(low_risk)

    assert 0.0 <= high_prob <= 1.0
    assert 0.0 <= low_prob <= 1.0
    assert high_prob > low_prob


def test_explain_returns_top_k_features(synthetic_feature_df):
    predictor, _ = FailurePredictor.train(synthetic_feature_df, model_version="test")
    features = {c: 1 for c in FEATURE_COLUMNS}

    explanation = predictor.explain(features, top_k=3)

    assert len(explanation) == 3
    for item in explanation:
        assert item["feature"] in FEATURE_COLUMNS
        assert "importance" in item and "value" in item


def test_save_and_load_roundtrip(tmp_path, synthetic_feature_df):
    predictor, _ = FailurePredictor.train(synthetic_feature_df, model_version="roundtrip-test")
    artifact_path = tmp_path / "model.joblib"
    predictor.save(str(artifact_path))

    loaded = FailurePredictor.load(str(artifact_path))
    assert loaded.model_version == "roundtrip-test"

    sample = {c: 1 for c in FEATURE_COLUMNS}
    assert loaded.predict_proba(sample) == pytest.approx(predictor.predict_proba(sample))


def test_predict_proba_raises_when_model_not_loaded():
    predictor = FailurePredictor()
    with pytest.raises(RuntimeError):
        predictor.predict_proba({c: 0 for c in FEATURE_COLUMNS})

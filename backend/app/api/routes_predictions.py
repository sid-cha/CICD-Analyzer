"""
api/routes_predictions.py
----------------------------
Exposes the trained failure predictor. The main use case: a pre-merge CI
step calls POST /predict with the diff/author/branch stats it already has
(no DB lookup needed) and gets a risk score back before running the full
(possibly expensive) test suite -- e.g. to decide whether to run the full
matrix or just a fast subset, or to warn a reviewer.
"""
from functools import lru_cache

from fastapi import APIRouter, HTTPException

from app.config import get_settings
from app.ml.failure_predictor import FailurePredictor
from app.schemas import PredictionOut, PredictionRequest

router = APIRouter(tags=["predictions"])
settings = get_settings()


@lru_cache
def _get_predictor() -> FailurePredictor:
    try:
        return FailurePredictor.load(settings.model_artifact_path)
    except FileNotFoundError as e:
        raise RuntimeError(
            f"No trained model found at {settings.model_artifact_path}. "
            f"Run `python -m app.ml.train --repository-id <id>` first."
        ) from e


@router.post("/predict", response_model=PredictionOut)
def predict(payload: PredictionRequest):
    try:
        predictor = _get_predictor()
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))

    features = payload.model_dump()
    probability = predictor.predict_proba(features)
    top_factors = predictor.explain(features)

    return PredictionOut(
        failure_probability=round(probability, 4),
        model_version=predictor.model_version,
        top_risk_factors=top_factors,
    )


@router.post("/predict/reload-model")
def reload_model():
    """Call this after retraining so the running API picks up the new
    artifact without a restart."""
    _get_predictor.cache_clear()
    return {"status": "model cache cleared, will reload on next /predict call"}

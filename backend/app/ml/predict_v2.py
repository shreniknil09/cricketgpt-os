import json
import math
from pathlib import Path

import joblib
import pandas as pd


ARTIFACT_DIR = (
    Path(__file__).resolve().parent.parent
    / "models"
    / "ml"
    / "v2"
)
MODEL_PATH = ARTIFACT_DIR / "model_v2.joblib"
METADATA_PATH = ARTIFACT_DIR / "metadata_v2.json"

_cached_model = None
_cached_metadata = None


def load_v2_artifacts():
    global _cached_model, _cached_metadata
    if _cached_model is not None and _cached_metadata is not None:
        return _cached_model, _cached_metadata

    if not MODEL_PATH.exists() or not METADATA_PATH.exists():
        raise FileNotFoundError(
            "V2 model artifacts not found. Run `python -m app.ml.train_v2_production` first."
        )

    _cached_model = joblib.load(MODEL_PATH)
    with METADATA_PATH.open("r", encoding="utf-8") as f:
        _cached_metadata = json.load(f)

    return _cached_model, _cached_metadata


def clear_v2_cache():
    global _cached_model, _cached_metadata
    _cached_model = None
    _cached_metadata = None


def predict_from_features(features: dict) -> dict:
    """Validate incoming diff_mean_* features and return match win probabilities."""
    model, metadata = load_v2_artifacts()
    required_cols = metadata["feature_columns"]

    missing = [c for c in required_cols if c not in features]
    if missing:
        raise ValueError(f"Missing required features ({len(missing)}): {missing[:5]}")

    row = {}
    for col in required_cols:
        val = features[col]
        try:
            num = float(val)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Feature '{col}' must be numeric, got {val!r}") from exc
        if not math.isfinite(num):
            raise ValueError(f"Feature '{col}' must be finite, got {val!r}")
        row[col] = num

    X = pd.DataFrame([row], columns=required_cols)
    probs = model.predict_proba(X)[0]

    team_a_prob = round(float(probs[1]) * 100.0, 2)
    team_b_prob = round(100.0 - team_a_prob, 2)
    predicted_winner = "team_a" if team_a_prob >= team_b_prob else "team_b"

    return {
        "predicted_winner": predicted_winner,
        "team_a_win_probability": team_a_prob,
        "team_b_win_probability": team_b_prob,
        "confidence": max(team_a_prob, team_b_prob),
        "model_version": metadata["model_version"],
        "prediction_point": metadata["prediction_point"],
    }

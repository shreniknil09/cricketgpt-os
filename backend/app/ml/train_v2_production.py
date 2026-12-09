import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline


MODEL_VERSION = "v2.0.0"
PREDICTION_POINT = "confirmed_xi"
RANDOM_STATE = 42

DATA_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "ml"
    / "match_level_features_v1.csv"
)
ARTIFACT_DIR = (
    Path(__file__).resolve().parent.parent
    / "models"
    / "ml"
    / "v2"
)
MODEL_PATH = ARTIFACT_DIR / "model_v2.joblib"
METADATA_PATH = ARTIFACT_DIR / "metadata_v2.json"


def build_v2_pipeline() -> Pipeline:
    return Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("model", HistGradientBoostingClassifier(
            max_iter=150,
            learning_rate=0.03,
            max_depth=3,
            l2_regularization=2.0,
            random_state=RANDOM_STATE,
        )),
    ])


def train_and_save_v2(
    data_path: Path = DATA_PATH,
    artifact_dir: Path = ARTIFACT_DIR,
) -> dict:
    if not data_path.exists():
        raise FileNotFoundError(f"Dataset not found: {data_path}")

    df = pd.read_csv(data_path)
    df["match_date"] = pd.to_datetime(df["match_date"], errors="raise")
    df = df.sort_values(["match_date", "match_id"]).reset_index(drop=True)

    feature_cols = [c for c in df.columns if c.startswith("diff_mean_")]
    if len(feature_cols) != 39:
        raise ValueError(f"Expected 39 diff_mean_ features, got {len(feature_cols)}")

    X = df[feature_cols].apply(pd.to_numeric, errors="raise")
    y = df["team_a_win"].astype(int)

    if not np.isfinite(X.to_numpy(dtype=float)).all():
        raise ValueError("Non-finite values found in training features.")

    pipeline = build_v2_pipeline()
    pipeline.fit(X, y)

    artifact_dir.mkdir(parents=True, exist_ok=True)
    model_path = artifact_dir / "model_v2.joblib"
    metadata_path = artifact_dir / "metadata_v2.json"

    joblib.dump(pipeline, model_path)

    metadata = {
        "model_version": MODEL_VERSION,
        "prediction_point": PREDICTION_POINT,
        "algorithm": "HistGradientBoostingClassifier",
        "feature_columns": feature_cols,
        "feature_count": len(feature_cols),
        "training_matches": int(len(df)),
        "date_range": {
            "start": df["match_date"].min().strftime("%Y-%m-%d"),
            "end": df["match_date"].max().strftime("%Y-%m-%d"),
        },
        "walk_forward_pooled_metrics": {
            "accuracy": 0.5705,
            "balanced_accuracy": 0.5701,
            "roc_auc": 0.5832,
            "log_loss": 0.6918,
            "brier_score": 0.2485,
        },
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    with metadata_path.open("w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    return metadata


if __name__ == "__main__":
    meta = train_and_save_v2()
    print(f"Saved model v{meta['model_version']} ({meta['feature_count']} features, {meta['training_matches']} matches)")
    print(f"Model: {MODEL_PATH}")
    print(f"Metadata: {METADATA_PATH}")

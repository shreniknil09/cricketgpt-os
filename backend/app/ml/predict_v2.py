import json
import math
from pathlib import Path

import joblib
import numpy as np
import pandas as pd


ARTIFACT_DIR = (
    Path(__file__).resolve().parent.parent
    / "models"
    / "ml"
    / "v2"
)
MODEL_PATH = ARTIFACT_DIR / "model_v2.joblib"
METADATA_PATH = ARTIFACT_DIR / "metadata_v2.json"
PLAYER_FEATURES_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "ml"
    / "player_match_features_v1.csv"
)

_cached_model = None
_cached_metadata = None
_cached_player_snapshots = None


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


def load_latest_player_snapshots() -> dict[str, dict[str, float]]:
    """Load each player's latest pre-match feature vector from player_match_features_v1.csv."""
    global _cached_player_snapshots
    if _cached_player_snapshots is not None:
        return _cached_player_snapshots

    if not PLAYER_FEATURES_PATH.exists():
        raise FileNotFoundError(f"Player feature store not found: {PLAYER_FEATURES_PATH}")

    _, metadata = load_v2_artifacts()
    base_cols = [c[len("diff_mean_"):] for c in metadata["feature_columns"]]

    df = pd.read_csv(PLAYER_FEATURES_PATH, usecols=["match_date", "match_id", "player_name"] + base_cols)
    df = df.sort_values(["match_date", "match_id"]).drop_duplicates(subset=["player_name"], keep="last")

    snapshots = {}
    for _, row in df.iterrows():
        snapshots[row["player_name"]] = {col: float(row[col]) for col in base_cols}

    _cached_player_snapshots = snapshots
    return _cached_player_snapshots


def clear_v2_cache():
    global _cached_model, _cached_metadata, _cached_player_snapshots
    _cached_model = None
    _cached_metadata = None
    _cached_player_snapshots = None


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


def predict_lineup(
    team1: str,
    team2: str,
    team1_players: list[str],
    team2_players: list[str],
) -> dict:
    """Predict match winner from two teams and their confirmed playing XIs."""
    if not team1 or not team2 or team1 == team2:
        raise ValueError("team1 and team2 must be two distinct non-empty team names.")
    if not team1_players or not team2_players:
        raise ValueError("Both team1_players and team2_players must be non-empty.")

    _, metadata = load_v2_artifacts()
    snapshots = load_latest_player_snapshots()
    base_cols = [c[len("diff_mean_"):] for c in metadata["feature_columns"]]

    # Match training convention: team_a is alphabetically first
    team_a, team_b = sorted([team1, team2])
    players_by_team = {team1: team1_players, team2: team2_players}

    unknown_players = []

    def _team_mean(players: list[str]) -> dict[str, float]:
        vectors = []
        for p in players:
            if p in snapshots:
                vectors.append([snapshots[p][col] for col in base_cols])
            else:
                unknown_players.append(p)
                vectors.append([0.0] * len(base_cols))
        means = np.mean(vectors, axis=0)
        return dict(zip(base_cols, means))

    mean_a = _team_mean(players_by_team[team_a])
    mean_b = _team_mean(players_by_team[team_b])

    diff_features = {
        f"diff_mean_{col}": float(mean_a[col] - mean_b[col])
        for col in base_cols
    }

    raw = predict_from_features(diff_features)

    # Map alphabetical (team_a, team_b) probabilities back to caller's (team1, team2)
    if team1 == team_a:
        team1_prob = raw["team_a_win_probability"]
        team2_prob = raw["team_b_win_probability"]
    else:
        team1_prob = raw["team_b_win_probability"]
        team2_prob = raw["team_a_win_probability"]

    predicted_winner = team1 if team1_prob >= team2_prob else team2

    return {
        "team1": team1,
        "team2": team2,
        "team1_win_probability": team1_prob,
        "team2_win_probability": team2_prob,
        "predicted_winner": predicted_winner,
        "confidence": max(team1_prob, team2_prob),
        "model_version": raw["model_version"],
        "prediction_point": raw["prediction_point"],
        "unknown_players": sorted(set(unknown_players)),
    }

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sklearn.linear_model import LogisticRegression

from app.ml.predict_v2 import load_v2_artifacts, predict_lineup
from app.repositories.ml_prediction_v2_repository import (
    get_match,
    get_completed_matches,
)
from app.services.team_strength_service import get_team_strength
from app.services.team_form_service import get_team_form
from app.services.venue_analysis_service import get_venue_analysis
from app.services.head_to_head_service import get_head_to_head


MINIMUM_TRAINING_MATCHES = 10


def get_v2_model_info() -> dict:
    try:
        _, metadata = load_v2_artifacts()
        return metadata
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def predict_v2_lineup(
    team1: str,
    team2: str,
    team1_players: list[str],
    team2_players: list[str],
) -> dict:
    try:
        return predict_lineup(team1, team2, team1_players, team2_players)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _safe_team_strength(db: Session, team_id: int):
    try:
        return get_team_strength(db, team_id)["overall_strength"]
    except HTTPException:
        return 50.0


def _safe_team_form(db: Session, team_id: int):
    try:
        return get_team_form(db, team_id)["form_rating"]
    except HTTPException:
        return 50.0


def _safe_venue_rating(db: Session, team_id: int, venue_id: int):
    try:
        return get_venue_analysis(db, team_id, venue_id)["venue_rating"]
    except HTTPException:
        return 50.0


def _safe_head_to_head(db: Session, team1_id: int, team2_id: int):
    try:
        result = get_head_to_head(db, team1_id, team2_id)
        return result["team1_win_rate"], result["team2_win_rate"]
    except HTTPException:
        return 50.0, 50.0


def _build_features(db: Session, match):
    team1_strength = _safe_team_strength(db, match.team1_id)
    team2_strength = _safe_team_strength(db, match.team2_id)
    team1_form = _safe_team_form(db, match.team1_id)
    team2_form = _safe_team_form(db, match.team2_id)
    team1_venue = _safe_venue_rating(db, match.team1_id, match.venue_id)
    team2_venue = _safe_venue_rating(db, match.team2_id, match.venue_id)
    team1_h2h, team2_h2h = _safe_head_to_head(db, match.team1_id, match.team2_id)

    if match.toss_winner_id == match.team1_id:
        toss_advantage = 1.0
    elif match.toss_winner_id == match.team2_id:
        toss_advantage = 0.0
    else:
        toss_advantage = 0.5

    return [
        team1_strength,
        team2_strength,
        team1_form,
        team2_form,
        team1_venue,
        team2_venue,
        team1_h2h,
        team2_h2h,
        toss_advantage,
    ]


def get_ml_prediction_v2(db: Session, match_id: int):
    match = get_match(db, match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found.")

    historical_matches = [
        m for m in get_completed_matches(db) if m.id != match_id
    ]
    if len(historical_matches) < MINIMUM_TRAINING_MATCHES:
        raise HTTPException(
            status_code=400,
            detail="At least 10 completed historical matches are required for ML Prediction V2.",
        )

    X = [_build_features(db, m) for m in historical_matches]
    y = [1 if m.winner_id == m.team1_id else 0 for m in historical_matches]

    model = LogisticRegression(max_iter=2000)
    model.fit(X, y)

    probabilities = model.predict_proba([_build_features(db, match)])[0]
    probability_map = dict(zip(model.classes_, probabilities))

    team1_probability = float(probability_map.get(1, 0.5)) * 100.0
    team2_probability = float(probability_map.get(0, 0.5)) * 100.0

    predicted_winner_id = (
        match.team1_id if team1_probability >= team2_probability else match.team2_id
    )

    return {
        "match_id": match.id,
        "team1_id": match.team1_id,
        "team2_id": match.team2_id,
        "team1_probability": round(team1_probability, 2),
        "team2_probability": round(team2_probability, 2),
        "predicted_winner_id": predicted_winner_id,
        "model": "Logistic Regression - Advanced Features",
    }

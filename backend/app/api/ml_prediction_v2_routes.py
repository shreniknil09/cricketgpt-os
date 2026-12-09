from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.ml_prediction_v2_schema import (
    LineupPredictionRequest,
    LineupPredictionResponse,
    MLPredictionV2Response,
)
from app.services.ml_prediction_v2_service import (
    get_ml_prediction_v2,
    get_v2_model_info,
    predict_v2_lineup,
)


router = APIRouter(
    prefix="/ml-prediction-v2",
    tags=["ML Prediction V2"],
)


@router.get("/model-info")
def read_v2_model_info():
    return get_v2_model_info()


@router.post("/predict-lineup", response_model=LineupPredictionResponse)
def predict_match_from_lineup(payload: LineupPredictionRequest):
    return predict_v2_lineup(
        team1=payload.team1,
        team2=payload.team2,
        team1_players=payload.team1_players,
        team2_players=payload.team2_players,
    )


@router.get("/{match_id}", response_model=MLPredictionV2Response)
def read_ml_prediction_v2(
    match_id: int,
    db: Session = Depends(get_db),
):
    return get_ml_prediction_v2(db, match_id)

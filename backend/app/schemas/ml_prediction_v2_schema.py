from pydantic import BaseModel, Field


class MLPredictionV2Response(BaseModel):
    match_id: int
    team1_id: int
    team2_id: int
    team1_probability: float
    team2_probability: float
    predicted_winner_id: int
    model: str


class LineupPredictionRequest(BaseModel):
    team1: str = Field(..., min_length=1)
    team2: str = Field(..., min_length=1)
    team1_players: list[str] = Field(..., min_length=1)
    team2_players: list[str] = Field(..., min_length=1)


class LineupPredictionResponse(BaseModel):
    team1: str
    team2: str
    team1_win_probability: float
    team2_win_probability: float
    predicted_winner: str
    confidence: float
    model_version: str
    prediction_point: str
    unknown_players: list[str]

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ml.assistant_v2 import answer_cricket_question


router = APIRouter(
    prefix="/assistant-v2",
    tags=["Assistant V2"],
)


class AssistantQuestionRequest(BaseModel):
    question: str = Field(..., min_length=1)


@router.post("/ask")
def ask_assistant(payload: AssistantQuestionRequest):
    try:
        return answer_cricket_question(payload.question)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

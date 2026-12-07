from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.prediction import PredictionRequest, ExplanationResponse
from app.services.explanation_service import explain_prediction

router = APIRouter(prefix="/explanations", tags=["Explainability"])


@router.post("/predict", response_model=ExplanationResponse)
def explain(
    payload: PredictionRequest,
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> ExplanationResponse:
    try:
        result = explain_prediction(payload.model_dump())
        return ExplanationResponse(**result)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="The calibrated model file is unavailable.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Could not explain this prediction.",
        ) from exc
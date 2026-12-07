from fastapi import APIRouter, Depends, Query, status

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.prediction_feedback import (
    FeedbackCategory,
    FeedbackReviewStatus,
    PredictionFeedbackCreate,
    PredictionFeedbackListResponse,
    PredictionFeedbackResponse,
    PredictionFeedbackStatusUpdate,
)
from app.services.prediction_feedback_service import (
    change_prediction_feedback_status,
    get_prediction_feedback,
    get_prediction_feedback_list,
    submit_prediction_feedback,
)

router = APIRouter(prefix="/prediction-feedback", tags=["Prediction Feedback"])


@router.post(
    "",
    response_model=PredictionFeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_feedback_endpoint(
    payload: PredictionFeedbackCreate,
    current_user: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PredictionFeedbackResponse:
    return submit_prediction_feedback(payload, reviewer=current_user)


@router.get("", response_model=PredictionFeedbackListResponse)
def list_feedback_endpoint(
    prediction_id: str | None = Query(default=None, min_length=1, max_length=64),
    review_status: FeedbackReviewStatus | None = Query(default=None),
    category: FeedbackCategory | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PredictionFeedbackListResponse:
    return get_prediction_feedback_list(
        prediction_id=prediction_id,
        review_status=review_status,
        category=category,
        limit=limit,
        skip=skip,
    )


@router.get("/{feedback_id}", response_model=PredictionFeedbackResponse)
def get_feedback_endpoint(
    feedback_id: str,
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> PredictionFeedbackResponse:
    return get_prediction_feedback(feedback_id)


@router.patch("/{feedback_id}/status", response_model=PredictionFeedbackResponse)
def update_feedback_status_endpoint(
    feedback_id: str,
    payload: PredictionFeedbackStatusUpdate,
    admin_user: UserResponse = Depends(require_roles("admin")),
) -> PredictionFeedbackResponse:
    return change_prediction_feedback_status(
        feedback_id=feedback_id,
        payload=payload,
        actor_id=admin_user.id,
    )

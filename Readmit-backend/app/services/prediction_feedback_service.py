from fastapi import HTTPException, status

from app.repositories.audit_repository import log_audit_event
from app.repositories.prediction_feedback_repository import (
    create_prediction_feedback,
    get_prediction_feedback_by_id,
    list_prediction_feedback,
    update_prediction_feedback_status,
)
from app.repositories.prediction_repository import get_prediction_result_by_id
from app.schemas.auth import UserResponse
from app.schemas.prediction_feedback import (
    VALID_FEEDBACK_STATUS_TRANSITIONS,
    PredictionFeedbackCreate,
    PredictionFeedbackListResponse,
    PredictionFeedbackResponse,
    PredictionFeedbackStatusUpdate,
)


def submit_prediction_feedback(
    payload: PredictionFeedbackCreate,
    reviewer: UserResponse,
) -> PredictionFeedbackResponse:
    """Submit staff feedback linked to an existing prediction_results document."""
    prediction = get_prediction_result_by_id(payload.prediction_id)
    if prediction is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Referenced prediction record not found.",
        )

    doc = create_prediction_feedback(
        {
            "prediction_id": payload.prediction_id,
            "reviewer_id": reviewer.id,
            "reviewer_role": reviewer.role,
            "category": payload.category,
            "comments": payload.comments,
        }
    )
    log_audit_event(
        event_type="prediction_feedback_submitted",
        resource_type="prediction_feedback",
        resource_id=doc["id"],
        status="success",
        metadata={
            "reviewer_id": reviewer.id,
            "prediction_id": payload.prediction_id,
            "category": payload.category,
        },
    )
    return PredictionFeedbackResponse(**doc)


def get_prediction_feedback(feedback_id: str) -> PredictionFeedbackResponse:
    doc = get_prediction_feedback_by_id(feedback_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prediction feedback not found.",
        )
    return PredictionFeedbackResponse(**doc)


def get_prediction_feedback_list(
    prediction_id: str | None = None,
    review_status: str | None = None,
    category: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> PredictionFeedbackListResponse:
    total, docs = list_prediction_feedback(
        prediction_id=prediction_id,
        review_status=review_status,
        category=category,
        limit=limit,
        skip=skip,
    )
    return PredictionFeedbackListResponse(
        total=total,
        limit=limit,
        skip=skip,
        items=[PredictionFeedbackResponse(**doc) for doc in docs],
    )


def change_prediction_feedback_status(
    feedback_id: str,
    payload: PredictionFeedbackStatusUpdate,
    actor_id: str,
) -> PredictionFeedbackResponse:
    """Transition feedback review_status safely."""
    existing = get_prediction_feedback_by_id(feedback_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prediction feedback not found.",
        )

    current_status = existing["review_status"]
    if payload.review_status == current_status:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Feedback is already '{current_status}'.",
        )

    allowed = VALID_FEEDBACK_STATUS_TRANSITIONS.get(current_status, set())
    if payload.review_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid review_status transition from '{current_status}' "
                f"to '{payload.review_status}'."
            ),
        )

    updated = update_prediction_feedback_status(
        feedback_id=feedback_id,
        review_status=payload.review_status,
        comments=payload.comments,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prediction feedback not found.",
        )

    log_audit_event(
        event_type="prediction_feedback_status_changed",
        resource_type="prediction_feedback",
        resource_id=updated["id"],
        status="success",
        metadata={
            "actor_id": actor_id,
            "review_status": updated["review_status"],
        },
    )
    return PredictionFeedbackResponse(**updated)

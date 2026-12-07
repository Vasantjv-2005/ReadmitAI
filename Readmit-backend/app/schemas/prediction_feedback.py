from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

FeedbackCategory = Literal[
    "calibrated_appropriateness",
    "overestimated_risk",
    "underestimated_risk",
    "data_quality_concern",
    "other",
]

FeedbackReviewStatus = Literal["submitted", "acknowledged", "resolved"]

VALID_FEEDBACK_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "submitted": {"acknowledged", "resolved"},
    "acknowledged": {"resolved"},
    "resolved": set(),
}


class PredictionFeedbackCreate(BaseModel):
    prediction_id: str = Field(min_length=1, max_length=64)
    category: FeedbackCategory
    comments: str | None = Field(
        default=None,
        max_length=500,
        description="Short review note; do not enter patient-identifying or sensitive clinical details.",
    )


class PredictionFeedbackStatusUpdate(BaseModel):
    review_status: FeedbackReviewStatus
    comments: str | None = Field(default=None, max_length=500)


class PredictionFeedbackResponse(BaseModel):
    id: str
    prediction_id: str
    reviewer_id: str
    reviewer_role: str
    category: FeedbackCategory
    comments: str | None = None
    review_status: FeedbackReviewStatus
    created_at: datetime
    updated_at: datetime


class PredictionFeedbackListResponse(BaseModel):
    total: int
    limit: int
    skip: int
    items: list[PredictionFeedbackResponse]

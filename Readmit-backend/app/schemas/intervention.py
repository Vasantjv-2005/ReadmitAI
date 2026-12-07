from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, model_validator

InterventionType = Literal[
    "phone_call",
    "follow_up_scheduling",
    "medication_reconciliation",
    "home_health_referral",
]

InterventionStatus = Literal[
    "pending",
    "in_progress",
    "completed",
    "unreachable",
    "cancelled",
]

InterventionOutcome = Literal[
    "follow_up_scheduled",
    "patient_reached_adherent",
    "barriers_identified",
    "declined_follow_up",
    "unable_to_reach",
    "cancelled_other",
]

VALID_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"in_progress", "completed", "unreachable", "cancelled"},
    "in_progress": {"completed", "unreachable", "cancelled"},
    "unreachable": {"in_progress", "completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


def validate_completion_date_str(value: str | None) -> str | None:
    """Validate YYYY-MM-DD calendar date and ensure it is not in the future."""
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("completion_date must be a valid YYYY-MM-DD date.") from exc
    if parsed > datetime.now(timezone.utc).date():
        raise ValueError("completion_date cannot be in the future.")
    return value


class InterventionCreate(BaseModel):
    patient_id: str = Field(min_length=1)
    discharge_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    intervention_type: InterventionType
    status: InterventionStatus = "pending"
    outcome: InterventionOutcome | None = None
    completion_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    notes: str | None = Field(
        default=None,
        max_length=300,
        description="Short operational note; do not enter patient-identifying or sensitive clinical details.",
    )

    @model_validator(mode="after")
    def validate_status_and_outcome(self) -> "InterventionCreate":
        validate_completion_date_str(self.completion_date)
        if self.status == "completed":
            if not self.completion_date or not self.outcome:
                raise ValueError(
                    "Completed interventions require both completion_date and outcome."
                )
        else:
            if self.completion_date is not None:
                raise ValueError(
                    "completion_date is only allowed when status is 'completed'."
                )
            if self.status in {"pending", "in_progress"} and self.outcome is not None:
                raise ValueError(
                    "outcome cannot be set while status is 'pending' or 'in_progress'."
                )
        return self


class InterventionUpdate(BaseModel):
    status: InterventionStatus | None = None
    outcome: InterventionOutcome | None = None
    completion_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    notes: str | None = Field(
        default=None,
        max_length=300,
        description="Short operational note; do not enter patient-identifying or sensitive clinical details.",
    )

    @model_validator(mode="after")
    def validate_date_format(self) -> "InterventionUpdate":
        validate_completion_date_str(self.completion_date)
        return self


class InterventionResponse(BaseModel):
    id: str
    patient_id: str
    discharge_date: str
    intervention_type: InterventionType
    status: InterventionStatus
    outcome: InterventionOutcome | None = None
    completion_date: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class InterventionOutcomeSummary(BaseModel):
    total_interventions: int
    by_status: dict[str, int]
    by_outcome: dict[str, int]
    by_intervention_type: dict[str, int]
    synthetic_data: bool = True
    notice: str
